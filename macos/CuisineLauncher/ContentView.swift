// The launcher's one window: start the server, open Cuisine, share on the LAN.
// Everything the window shows comes from ServerController; the view holds no
// server state of its own.

import SwiftUI

struct ContentView: View {
    @ObservedObject var controller: ServerController

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            header
            primaryActions
            lanSection
            Divider()
            DisclosureGroup("Journal") { logView }
            DisclosureGroup("Réglages") { settingsView }
        }
        .padding(20)
        .frame(minWidth: 440, minHeight: 320)
    }

    // ------------------------------------------------------------------

    private var header: some View {
        HStack(spacing: 10) {
            Circle()
                .fill(statusColor)
                .frame(width: 10, height: 10)
            Text("Cuisine")
                .font(.headline)
            Text(statusText)
                .foregroundStyle(.secondary)
                .font(.subheadline)
        }
    }

    private var statusColor: Color {
        switch controller.state {
        case .stopped: .secondary
        case .starting: .orange
        case .running: .green
        case .failed: .red
        }
    }

    private var statusText: String {
        switch controller.state {
        case .stopped: "arrêté"
        case .starting(let lan): lan ? "démarrage du partage…" : "démarrage…"
        case .running(_, let lan): lan ? "partagé sur le réseau local" : "prêt sur cette machine"
        case .failed: "erreur — voir le journal"
        }
    }

    // ------------------------------------------------------------------

    private var primaryActions: some View {
        HStack(spacing: 10) {
            Button("Ouvrir Cuisine") { controller.openCuisine() }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
                .disabled({
                    if case .starting = controller.state { return true }
                    return false
                }())
            if controller.isRunning || {
                if case .starting = controller.state { return true }
                return false
            }() {
                Button("Arrêter le serveur") { controller.stop() }
                    .controlSize(.large)
            }
            if controller.isRunning {
                Button("Rouvrir dans le navigateur") { controller.openInBrowser() }
                    .controlSize(.large)
            }
        }
    }

    // ------------------------------------------------------------------

    private var lanSection: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Sur le téléphone (réseau local)")
                .font(.subheadline.weight(.semibold))
            if case let .running(url, lan) = controller.state, lan {
                Text("Ouvrez cette adresse sur le téléphone, ou flashez le QR code.")
                    .foregroundStyle(.secondary)
                    .font(.callout)
                HStack(alignment: .top, spacing: 14) {
                    if let image = qrCodeImage(for: url) {
                        Image(nsImage: image)
                            .interpolation(.none)
                            .resizable()
                            .frame(width: 140, height: 140)
                    }
                    VStack(alignment: .leading, spacing: 8) {
                        Text(url)
                            .font(.system(.callout, design: .monospaced))
                            .textSelection(.enabled)
                            .fixedSize(horizontal: false, vertical: true)
                        HStack {
                            Button("Copier l'adresse") { copyToPasteboard(url) }
                            Button("Ouvrir ici") {
                                if let parsed = URL(string: url) {
                                    NSWorkspace.shared.open(parsed)
                                }
                            }
                        }
                    }
                }
                Button("Arrêter le partage et revenir à localhost") {
                    controller.restart(lan: false)
                }
                .controlSize(.small)
            } else {
                Text("Relance le serveur en mode --lan : la page devient accessible "
                    + "depuis un téléphone de la maison, derrière un jeton. "
                    + "Le chat et les données restent les mêmes.")
                    .foregroundStyle(.secondary)
                    .font(.callout)
                    .fixedSize(horizontal: false, vertical: true)
                Button("Partager sur le réseau local") { controller.restart(lan: true) }
                    .disabled({
                        if case .starting = controller.state { return true }
                        return false
                    }())
                if case .running = controller.state {
                    Text("Un serveur tourne déjà en localhost : le partage le remplacera.")
                        .foregroundStyle(.secondary)
                        .font(.caption)
                }
            }
        }
    }

    // ------------------------------------------------------------------

    private var logView: some View {
        ScrollView {
            Text(controller.logLines.joined(separator: "\n"))
                .font(.system(.caption, design: .monospaced))
                .textSelection(.enabled)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
        .frame(maxHeight: 160)
        .overlay(
            RoundedRectangle(cornerRadius: 6)
                .stroke(Color.secondary.opacity(0.3))
        )
    }

    private var settingsView: some View {
        VStack(alignment: .leading, spacing: 8) {
            LabeledContent("Projet") {
                TextField("Chemin du checkout", text: $controller.projectPath)
                    .textFieldStyle(.roundedBorder)
                    .frame(width: 320)
            }
            LabeledContent("Port") {
                TextField("8765", value: $controller.port, format: .number)
                    .textFieldStyle(.roundedBorder)
                    .frame(width: 80)
            }
            Text("Le serveur est lancé avec le venv du projet "
                + "(<projet>/.venv/bin/python -u -m cycling_coach.web). "
                + "Ces réglages s'appliquent au prochain démarrage.")
                .foregroundStyle(.secondary)
                .font(.caption)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    // ------------------------------------------------------------------

    private func copyToPasteboard(_ text: String) {
        let pasteboard = NSPasteboard.general
        pasteboard.clearContents()
        pasteboard.setString(text, forType: .string)
    }
}
