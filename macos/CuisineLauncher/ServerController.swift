// The web app's server, as a child process of this app.
//
// The launcher runs the same entry point a terminal would — the project's own
// venv, `python -u -m cycling_mcp.web` — with PYTHONPATH pointed at the
// checkout's src, so the code served is the code in the working tree, not
// whichever copy an editable install happens to name. `-u` is load-bearing:
// without it Python block-buffers stdout into the pipe and the "Cuisine : …"
// line that says the server is up never arrives until the process exits.
//
// Readiness is parsed from the server's own output rather than guessed from a
// sleep: the localhost line, or the LAN header followed by the token URL. A
// short HTTP probe then confirms the socket answers before the browser opens —
// any HTTP response counts, including the LAN's 401 without a token, because a
// refused request still proves the server is listening.

import AppKit
import Foundation

final class ServerController: ObservableObject {
    enum State: Equatable {
        case stopped
        case starting(lan: Bool)
        case running(url: String, lan: Bool)
        case failed(String)
    }

    @Published private(set) var state: State = .stopped
    @Published private(set) var logLines: [String] = []

    private var process: Process?
    private var outputPipe: Pipe?
    private var readinessWork: DispatchWorkItem?

    // Settings, persisted. The defaults match this repo's own checkout layout.
    @Published var projectPath: String {
        didSet { UserDefaults.standard.set(projectPath, forKey: "projectPath") }
    }
    @Published var port: Int {
        didSet { UserDefaults.standard.set(port, forKey: "port") }
    }

    init() {
        let defaults = UserDefaults.standard
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        self.projectPath = defaults.string(forKey: "projectPath")
            ?? "\(home)/workspace/cycling-coach-mcp"
        self.port = defaults.object(forKey: "port") as? Int ?? 8765
        // Quitting the app stops the server; a child left running would hold
        // the port and the next launch would fail to bind it.
        NotificationCenter.default.addObserver(
            self,
            selector: #selector(applicationWillTerminate),
            name: NSApplication.willTerminateNotification,
            object: nil
        )
    }

    @objc private func applicationWillTerminate() {
        stop()
    }

    var isRunning: Bool {
        if case .running = state { return true }
        return false
    }

    var currentURL: String? {
        if case let .running(url, _) = state { return url }
        return nil
    }

    // ------------------------------------------------------------------
    // start / stop
    // ------------------------------------------------------------------

    func start(lan: Bool) {
        if isRunning || process != nil { return }
        logLines = []
        state = .starting(lan: lan)

        let python = "\(projectPath)/.venv/bin/python"
        guard FileManager.default.isExecutableFile(atPath: python) else {
            fail("Python introuvable à \(python) — le venv du projet est-il créé ?")
            return
        }

        let process = Process()
        process.executableURL = URL(fileURLWithPath: python)
        process.arguments = ["-u", "-m", "cycling_mcp.web", "--port", String(port)]
            + (lan ? ["--lan"] : [])
        process.currentDirectoryURL = URL(fileURLWithPath: projectPath, isDirectory: true)
        var environment = ProcessInfo.processInfo.environment
        let src = "\(projectPath)/src"
        environment["PYTHONPATH"] = environment["PYTHONPATH"].map { "\(src):\($0)" } ?? src
        process.environment = environment

        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        self.process = process
        self.outputPipe = pipe

        do {
            try process.run()
        } catch {
            fail("Impossible de lancer le serveur : \(error.localizedDescription)")
            return
        }

        // The server prints its URL, then uvicorn binds. Readiness is parsed
        // from those lines; the probe below confirms the socket answers.
        var buffered = ""
        var lanHeaderSeen = false
        pipe.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            guard !data.isEmpty, let self else { return }
            let text = String(decoding: data, as: UTF8.self)
            buffered += text
            var lines: [String] = []
            while let range = buffered.firstRange(of: "\n") {
                lines.append(String(buffered[..<range.lowerBound]))
                buffered = String(buffered[range.upperBound...])
            }
            for line in lines {
                self.handleServerLine(line, lan: lan, lanHeaderSeen: &lanHeaderSeen)
            }
        }

        process.terminationHandler = { [weak self] proc in
            DispatchQueue.main.async {
                guard let self, self.process === proc else { return }
                self.process = nil
                self.outputPipe = nil
                self.readinessWork?.cancel()
                // A server that exits on its own (port already in use, say)
                // is a failure unless we asked it to stop.
                if case .starting = self.state {
                    self.fail("Le serveur s'est arrêté au démarrage. Voir le journal.")
                } else if case .running = self.state {
                    self.state = .stopped
                    self.appendLog("— serveur arrêté —")
                }
            }
        }

        // A server that never prints its URL is not coming up; say so with the
        // log attached rather than spinning forever.
        let work = DispatchWorkItem { [weak self] in
            guard let self else { return }
            if case .starting = self.state {
                self.fail("Le serveur ne répond pas après 20 s. Voir le journal.")
                self.stop()
            }
        }
        readinessWork = work
        DispatchQueue.main.asyncAfter(deadline: .now() + 20, execute: work)
    }

    func stop() {
        readinessWork?.cancel()
        readinessWork = nil
        outputPipe?.fileHandleForReading.readabilityHandler = nil
        if let process, process.isRunning {
            process.terminate()
        }
        process = nil
        outputPipe = nil
        state = .stopped
    }

    /// Stop, then start again — used to switch between localhost and LAN, which
    /// are two different binds of the same port.
    func restart(lan: Bool) {
        stop()
        // Let the termination handler and the port release settle.
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) { [weak self] in
            self?.start(lan: lan)
        }
    }

    // ------------------------------------------------------------------
    // output parsing
    // ------------------------------------------------------------------

    private func handleServerLine(_ line: String, lan: Bool, lanHeaderSeen: inout Bool) {
        let trimmed = line.trimmingCharacters(in: .whitespaces)
        if trimmed.isEmpty { return }
        appendLog(line)

        // The server prints its URL *before* uvicorn binds, so a port already
        // held by another process looks like success for a moment — and the
        // readiness probe would then happily answer from the OTHER server,
        // serving a stale copy of the app. Name the conflict instead.
        if trimmed.contains("address already in use") || trimmed.contains("Errno 48") {
            let port = self.port
            DispatchQueue.main.async { [weak self] in
                self?.fail(
                    "Le port \(port) est déjà utilisé : un autre serveur Cuisine tourne "
                    + "peut-être déjà. Arrêtez-le, ou changez de port dans les Réglages."
                )
            }
            return
        }

        let url: String?
        if trimmed.hasPrefix("Cuisine : http") {
            url = String(trimmed.dropFirst("Cuisine : ".count))
        } else if trimmed.contains("Cuisine sur le réseau local") {
            lanHeaderSeen = true
            url = nil
        } else if lanHeaderSeen && trimmed.hasPrefix("http") {
            // The token URL is printed indented on the line after the header.
            url = trimmed
        } else {
            url = nil
        }
        guard let url else { return }
        lanHeaderSeen = false
        probeThenRun(url: url, lan: lan)
    }

    /// The URL is printed before uvicorn finishes binding; open the browser
    /// only once the socket actually answers.
    private func probeThenRun(url: String, lan: Bool) {
        guard let probeURL = URL(string: url) else {
            state = .running(url: url, lan: lan)
            return
        }
        var attempts = 0
        func probe() {
            attempts += 1
            let request = URLRequest(url: probeURL, timeoutInterval: 2)
            URLSession.shared.dataTask(with: request) { [weak self] _, response, _ in
                DispatchQueue.main.async {
                    guard let self else { return }
                    if response is HTTPURLResponse {
                        // Any status — including the LAN's 401 without a token —
                        // proves the server is listening.
                        self.readinessWork?.cancel()
                        self.markRunning(url: url, lan: lan)
                    } else if attempts < 20, case .starting = self.state {
                        DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) { probe() }
                    } else if case .starting = self.state {
                        // The URL was printed but nothing answers: still show it,
                        // the log says why it may not load.
                        self.markRunning(url: url, lan: lan)
                    }
                }
            }.resume()
        }
        probe()
    }

    private func markRunning(url: String, lan: Bool) {
        state = .running(url: url, lan: lan)
        appendLog("— prêt : \(url)")
        if pendingOpen {
            pendingOpen = false
            openInBrowser()
        }
    }

    // ------------------------------------------------------------------
    // browser
    // ------------------------------------------------------------------

    func openInBrowser() {
        guard let url = currentURL, let parsed = URL(string: url) else { return }
        NSWorkspace.shared.open(parsed)
    }

    /// Open (starting the server first when needed). Localhost only; the LAN
    /// share is its own explicit action.
    func openCuisine() {
        if isRunning {
            openInBrowser()
        } else {
            start(lan: false)
            pendingOpen = true
        }
    }

    private var pendingOpen = false

    // ------------------------------------------------------------------
    // helpers
    // ------------------------------------------------------------------

    private func appendLog(_ line: String) {
        DispatchQueue.main.async { [weak self] in
            guard let self else { return }
            self.logLines.append(line)
            if self.logLines.count > 200 {
                self.logLines.removeFirst(self.logLines.count - 200)
            }
        }
    }

    private func fail(_ message: String) {
        appendLog("!! \(message)")
        state = .failed(message)
        outputPipe?.fileHandleForReading.readabilityHandler = nil
        if let process, process.isRunning {
            process.terminate()
        }
        process = nil
        outputPipe = nil
    }
}
