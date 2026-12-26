//
//  ContentView.swift
//  Cuisine
//
//  Root of the UI: routes between the permission gate and the tab bar,
//  re-checking authorization every time the app becomes active so a user who
//  fixed the permission in Settings comes back into the app.
//

import SwiftUI

struct ContentView: View {
    let model: AppModel

    var body: some View {
        Group {
            switch model.authState {
            case .unknown:
                ProgressView()
            case .notDetermined, .denied:
                PermissionGateView(model: model)
            case .authorized:
                MainTabView(model: model)
            }
        }
        .task {
            await model.bootstrap()
        }
        .onReceive(NotificationCenter.default.publisher(for: UIApplication.didBecomeActiveNotification)) { _ in
            Task { await model.bootstrap() }
        }
    }
}

private struct MainTabView: View {
    let model: AppModel

    var body: some View {
        TabView {
            TodayView(model: model)
                .tabItem { Label("Aujourd’hui", systemImage: "sun.max.fill") }
            HistoryView(model: model)
                .tabItem { Label("Historique", systemImage: "clock.fill") }
            SettingsView(model: model)
                .tabItem { Label("Réglages", systemImage: "gearshape.fill") }
        }
    }
}

#Preview {
    let model = AppModel(source: MockDataSource())
    model.authState = .authorized
    model.week = (model.source as? MockDataSource)?.sampleWeek() ?? []
    return ContentView(model: model)
}
