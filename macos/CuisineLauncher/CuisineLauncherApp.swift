// Cuisine for Mac — a one-click launcher for the Cuisine web app.
//
// The window starts the project's own web server as a child process and opens
// the browser when it answers. Closing the window quits the app, and quitting
// stops the server: nothing is left holding the port.

import SwiftUI

@main
struct CuisineLauncherApp: App {
    @StateObject private var controller = ServerController()
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate

    var body: some Scene {
        WindowGroup {
            ContentView(controller: controller)
        }
        .commands {
            CommandGroup(after: .appInfo) {
                Button("Ouvrir Cuisine") { controller.openCuisine() }
                    .keyboardShortcut("o", modifiers: .command)
                Button("Arrêter le serveur") { controller.stop() }
                    .keyboardShortcut(".", modifiers: .command)
                Divider()
                Button("Partager sur le réseau local") { controller.restart(lan: true) }
                Button("Revenir à localhost") { controller.restart(lan: false) }
            }
        }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    // A launcher with no window left is done: quitting also stops the server
    // (ServerController observes willTerminateNotification).
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }
}
