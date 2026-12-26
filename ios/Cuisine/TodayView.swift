//
//  TodayView.swift
//  Cuisine
//
//  The Today screen: calories eaten, calories burned (active + basal), the
//  difference, the day's workouts and meals, and the entry point to quick-add.
//

import SwiftUI

struct TodayView: View {
    let model: AppModel

    @State private var showingQuickAdd = false

    var body: some View {
        NavigationStack {
            VStack(spacing: 0) {
                Group {
                    if let summary = model.today {
                        todayList(summary)
                    } else if let error = model.lastError {
                        ContentUnavailableView {
                            Label("Impossible de charger la journée", systemImage: "exclamationmark.triangle")
                        } description: {
                            Text(error)
                        } actions: {
                            Button("Réessayer") {
                                Task { await model.refresh() }
                            }
                            .buttonStyle(.borderedProminent)
                        }
                    } else {
                        ProgressView()
                    }
                }

                // The primary action stays pinned at the bottom of the
                // scrolling view, within one-handed reach, instead of scrolling
                // away with the list.
                if model.today != nil {
                    Divider()
                    Button {
                        showingQuickAdd = true
                    } label: {
                        Label("Ajouter un repas", systemImage: "plus")
                            .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.large)
                    .padding(.horizontal)
                    .padding(.vertical, 10)
                }
            }
            .navigationTitle("Aujourd’hui")
            .sheet(isPresented: $showingQuickAdd) {
                QuickAddSheet(model: model, recentFoods: model.recentFoods)
            }
        }
    }

    @ViewBuilder
    private func todayList(_ summary: DaySummary) -> some View {
        List {
            Section {
                DayStatsView(summary: summary)
            } footer: {
                Text("Valeurs en kcal. Différence = dépense − apports.")
            }

            Section("Entraînement") {
                if summary.workouts.isEmpty {
                    Text("Aucune séance enregistrée aujourd’hui.")
                        .foregroundStyle(.secondary)
                } else {
                    ForEach(summary.workouts) { workout in
                        WorkoutRow(workout: workout)
                    }
                }
            }

            Section("Repas") {
                if summary.foods.isEmpty {
                    ContentUnavailableView {
                        Label("Aucun repas", systemImage: "fork.knife")
                    } description: {
                        Text("Ajoutez ce que vous avez mangé en quelques secondes.")
                    } actions: {
                        Button("Ajouter un repas") {
                            showingQuickAdd = true
                        }
                        .buttonStyle(.borderedProminent)
                    }
                } else {
                    ForEach(summary.foods) { food in
                        FoodRow(food: food)
                    }
                }
            }

            if model.isMock {
                Section {
                    EmptyView()
                } footer: {
                    Text("Mode démonstration : Santé n’est pas disponible sur le simulateur, ces données sont fictives.")
                }
            }
        }
        .refreshable {
            await model.refresh()
        }
    }
}

// MARK: - Day stats

/// The three headline numbers. Side by side at regular type sizes, stacked
/// when Dynamic Type grows into accessibility categories so nothing truncates.
private struct DayStatsView: View {
    let summary: DaySummary

    @Environment(\.dynamicTypeSize) private var dynamicTypeSize

    private var differenceWord: String {
        if summary.differenceKcal > 1 { "déficit" }
        else if summary.differenceKcal < -1 { "excédent" }
        else { "à l’équilibre" }
    }

    private var differenceTint: Color {
        if summary.differenceKcal > 1 { .green }
        else if summary.differenceKcal < -1 { .orange }
        else { .secondary }
    }

    var body: some View {
        if dynamicTypeSize.isAccessibilitySize {
            VStack(alignment: .leading, spacing: 12) {
                statRow(label: "Mangées", value: Fr.kcal(summary.eatenKcal), caption: foodsCaption)
                statRow(label: "Brûlées", value: Fr.kcal(summary.burnedKcal), caption: basalCaption)
                statRow(label: "Différence", value: Fr.kcal(abs(summary.differenceKcal)),
                        caption: differenceWord, valueTint: differenceTint)
            }
            .padding(.vertical, 4)
        } else {
            HStack(alignment: .top, spacing: 16) {
                statColumn(label: "Mangées", value: Fr.number(summary.eatenKcal), caption: foodsCaption)
                Divider()
                statColumn(label: "Brûlées", value: Fr.number(summary.burnedKcal), caption: basalCaption)
                Divider()
                statColumn(label: "Différence", value: Fr.number(abs(summary.differenceKcal)),
                           caption: differenceWord, isEmphasized: true, valueTint: differenceTint)
            }
            .padding(.vertical, 8)
        }
    }

    private var foodsCaption: String {
        summary.foods.isEmpty ? "aucun repas" : "\(summary.foods.count) repas"
    }

    private var basalCaption: String? {
        summary.basalKcal > 0 ? "dont \(Fr.number(summary.basalKcal)) au repos" : nil
    }

    private func statColumn(label: String, value: String, caption: String?,
                            isEmphasized: Bool = false, valueTint: Color = .primary) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(value)
                .font(isEmphasized ? .title.bold() : .title2)
                .fontWeight(isEmphasized ? nil : .semibold)
                .monospacedDigit()
                .foregroundStyle(valueTint)
            Text(label)
                .font(.subheadline)
                .foregroundStyle(.secondary)
            if let caption {
                Text(caption)
                    .font(.caption)
                    .foregroundStyle(isEmphasized ? valueTint : Color(uiColor: .secondaryLabel))
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func statRow(label: String, value: String, caption: String?,
                         valueTint: Color = .primary) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text("\(label) · \(value)")
                .font(.headline)
                .monospacedDigit()
                .foregroundStyle(valueTint)
            if let caption {
                Text(caption)
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
        }
    }
}

// MARK: - Rows

private struct WorkoutRow: View {
    let workout: WorkoutEntry

    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: workout.symbol)
                .font(.title2)
                .foregroundStyle(.secondary)
                .frame(width: 28)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(workout.typeName)
                    .font(.headline)
                Text(subtitle)
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            Spacer()
            Text(Fr.duration(workout.duration))
                .font(.subheadline)
                .monospacedDigit()
        }
        .accessibilityElement(children: .combine)
    }

    private var subtitle: String {
        var parts = [Fr.timeLabel(workout.startDate)]
        if let kcal = workout.activeKcal {
            parts.append(Fr.kcal(kcal))
        }
        return parts.joined(separator: " · ")
    }
}

private struct FoodRow: View {
    let food: FoodEntry

    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: "fork.knife")
                .font(.title3)
                .foregroundStyle(.secondary)
                .frame(width: 28)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(food.name)
                    .font(.headline)
                Text(Fr.timeLabel(food.date))
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            Spacer()
            Text(Fr.kcal(food.kcal))
                .font(.subheadline)
                .monospacedDigit()
        }
        .accessibilityElement(children: .combine)
    }
}

#Preview {
    let model = AppModel(source: MockDataSource())
    model.authState = .authorized
    model.week = (model.source as? MockDataSource)?.sampleWeek() ?? []
    return TodayView(model: model)
}
