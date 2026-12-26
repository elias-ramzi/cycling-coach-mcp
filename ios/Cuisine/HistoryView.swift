//
//  HistoryView.swift
//  Cuisine
//
//  The last seven days, most recent first: eaten, burned and the difference
//  per day. Read-only in v1.
//

import SwiftUI

struct HistoryView: View {
    let model: AppModel

    var body: some View {
        NavigationStack {
            Group {
                if model.week.isEmpty, let error = model.lastError {
                    ContentUnavailableView {
                        Label("Impossible de charger l’historique", systemImage: "exclamationmark.triangle")
                    } description: {
                        Text(error)
                    } actions: {
                        Button("Réessayer") {
                            Task { await model.refresh() }
                        }
                        .buttonStyle(.borderedProminent)
                    }
                } else if model.week.isEmpty {
                    ProgressView()
                } else {
                    List {
                        Section(header: Text("7 derniers jours"), footer: Text("Valeurs en kcal. Différence = dépense − apports.")) {
                            ForEach(model.week.reversed()) { day in
                                HistoryRow(day: day)
                            }
                        }
                    }
                    .refreshable {
                        await model.refresh()
                    }
                }
            }
            .navigationTitle("Historique")
        }
    }
}

private struct HistoryRow: View {
    let day: DaySummary

    private var differenceWord: String {
        if day.differenceKcal > 1 { "déficit" }
        else if day.differenceKcal < -1 { "excédent" }
        else { "à l’équilibre" }
    }

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 12) {
            VStack(alignment: .leading, spacing: 2) {
                Text(Fr.dayLabel(day.date))
                    .font(.headline)
                Text(subtitle)
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            Spacer()
            VStack(alignment: .trailing, spacing: 2) {
                Text(Fr.number(abs(day.differenceKcal)))
                    .font(.headline)
                    .monospacedDigit()
                Text(differenceWord)
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
        }
        .padding(.vertical, 4)
        .accessibilityElement(children: .combine)
    }

    private var subtitle: String {
        var parts = ["\(Fr.number(day.eatenKcal)) mangées", "\(Fr.number(day.burnedKcal)) brûlées"]
        if !day.workouts.isEmpty {
            parts.append(day.workouts.count == 1 ? "1 séance" : "\(day.workouts.count) séances")
        }
        return parts.joined(separator: " · ")
    }
}

#Preview {
    let model = AppModel(source: MockDataSource())
    model.authState = .authorized
    model.week = (model.source as? MockDataSource)?.sampleWeek() ?? []
    return HistoryView(model: model)
}
