//
//  SettingsView.swift
//  Cuisine
//
//  Small settings tab: where the data comes from, the HealthKit authorization
//  state with a way to the system Settings, and the app version.
//

import SwiftUI

struct SettingsView: View {
    let model: AppModel

    private var statusLabel: String {
        switch model.authState {
        case .unknown: "…"
        case .notDetermined: "Non demandée"
        case .authorized: "Autorisée"
        case .denied: "Refusée"
        }
    }

    private var statusTint: Color {
        model.authState == .denied ? Color.red : Color(uiColor: .secondaryLabel)
    }

    private var versionString: String {
        let info = Bundle.main.infoDictionary
        let version = info?["CFBundleShortVersionString"] as? String ?? "1.0"
        let build = info?["CFBundleVersion"] as? String ?? "1"
        return "\(version) (\(build))"
    }

    var body: some View {
        NavigationStack {
            List {
                Section(header: Text("Santé"), footer: Text("Pour modifier les autorisations : Réglages › Santé › Accès aux données et appareils › Cuisine.")) {
                    LabeledContent("Accès aux données") {
                        Text(statusLabel).foregroundStyle(statusTint)
                    }
                    Button("Gérer dans les Réglages") {
                        AppLinks.openSettings()
                    }
                }

                Section(header: Text("Données"), footer: dataFooter) {
                    LabeledContent("Source") {
                        Text(model.isMock ? "Démonstration" : "Apple Santé")
                            .foregroundStyle(.secondary)
                    }
                }

                Section(header: Text("À propos"), footer: Text("Compagnon iOS de Cuisine, l’interface web du coach cycling-coach-mcp.")) {
                    LabeledContent("Version") {
                        Text(versionString)
                            .foregroundStyle(.secondary)
                    }
                }
            }
            .navigationTitle("Réglages")
        }
    }

    @ViewBuilder
    private var dataFooter: some View {
        if model.isMock {
            Text("Santé n’est pas disponible sur cet appareil : les écrans tournent sur des données fictives.")
        } else {
            Text("Cuisine lit et écrit uniquement dans l’app Santé de cet iPhone. Aucune donnée n’est envoyée à un serveur.")
        }
    }
}

#Preview {
    let model = AppModel(source: MockDataSource())
    model.authState = .authorized
    return SettingsView(model: model)
}
