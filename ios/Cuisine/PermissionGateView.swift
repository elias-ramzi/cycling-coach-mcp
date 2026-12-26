//
//  PermissionGateView.swift
//  Cuisine
//
//  Shown instead of the tab bar until HealthKit access is sorted. The
//  not-determined state is a pre-alert screen: one button, "Continuer", whose
//  only job is to open the system permission sheet. The denied state explains
//  what is blocked and how to fix it in Settings.
//

import SwiftUI

struct PermissionGateView: View {
    let model: AppModel

    @State private var isRequesting = false

    private var isDenied: Bool { model.authState == .denied }

    var body: some View {
        ScrollView {
            VStack(spacing: 24) {
                Image(systemName: isDenied ? "heart.slash.fill" : "heart.fill")
                    .font(.system(size: 56))
                    .foregroundStyle(isDenied ? AnyShapeStyle(.secondary) : AnyShapeStyle(Color.red))
                    .accessibilityHidden(true)

                Text(title)
                    .font(.largeTitle.bold())
                    .multilineTextAlignment(.center)

                Text(bodyText)
                    .font(.body)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)

                if !isDenied {
                    VStack(alignment: .leading, spacing: 10) {
                        Label("Lecture : calories, dépense énergétique, entraînements", systemImage: "eye")
                        Label("Écriture : les repas que vous ajoutez", systemImage: "pencil")
                    }
                    .font(.subheadline)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }

                buttons
            }
            .padding(32)
            .frame(maxWidth: .infinity)
        }
    }

    @ViewBuilder
    private var buttons: some View {
        if isDenied {
            Button("Ouvrir les Réglages") {
                AppLinks.openSettings()
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.large)

            Button("Réessayer") {
                Task { await model.bootstrap() }
            }
            .buttonStyle(.bordered)
            .controlSize(.large)
        } else {
            // Pre-alert screen: a single button that opens the system alert,
            // nothing else (HIG › Privacy › Requesting permission).
            Button {
                isRequesting = true
                Task {
                    await model.requestAuthorization()
                    isRequesting = false
                }
            } label: {
                if isRequesting {
                    ProgressView()
                } else {
                    Text("Continuer")
                }
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.large)
            .disabled(isRequesting)
        }
    }

    private var title: String {
        isDenied ? "L’accès à Santé est refusé" : "Connecter Cuisine à Santé"
    }

    private var bodyText: String {
        if isDenied {
            return "Sans autorisation, Cuisine ne peut ni lire votre journée ni enregistrer vos repas. Pour rétablir l’accès : Réglages › Santé › Accès aux données et appareils › Cuisine."
        }
        return "Cuisine affiche vos calories mangées et brûlées et vos entraînements, lus directement dans l’app Santé. Vos données restent sur votre iPhone : aucun compte, aucun serveur."
    }
}

#Preview("Pas encore autorisé") {
    let model = AppModel(source: MockDataSource())
    model.authState = .notDetermined
    return PermissionGateView(model: model)
}

#Preview("Refusé") {
    let model = AppModel(source: MockDataSource())
    model.authState = .denied
    return PermissionGateView(model: model)
}
