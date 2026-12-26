//
//  QuickAddSheet.swift
//  Cuisine
//
//  The quick-add flow: name, calories, date — a few taps. Recent foods are
//  offered as one-tap suggestions that prefill both name and calories.
//  Writes a dietaryEnergyConsumed sample to HealthKit via the data source.
//

import SwiftUI

struct QuickAddSheet: View {
    let model: AppModel
    let recentFoods: [FoodEntry]

    @Environment(\.dismiss) private var dismiss
    @State private var name = ""
    @State private var kcalText = ""
    @State private var date = Date()
    @State private var isSaving = false
    @State private var errorMessage: String?

    private var kcal: Int? { Int(kcalText) }

    private var trimmedName: String {
        name.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private var isValid: Bool {
        guard !trimmedName.isEmpty, let kcal else { return false }
        return (1...5_000).contains(kcal)
    }

    @ViewBuilder
    private var recentFoodsFooter: some View {
        if !recentFoods.isEmpty {
            Text("Touchez un repas récent pour le reprendre.")
        }
    }

    @ViewBuilder
    private var caloriesFooter: some View {
        if let kcal, !(1...5_000).contains(kcal) {
            Text("Entre 1 et 5 000 kcal.")
                .foregroundStyle(.red)
        } else {
            Text("En kilocalories.")
        }
    }

    var body: some View {
        NavigationStack {
            Form {
                if let errorMessage {
                    Section {
                        Text(errorMessage)
                            .font(.subheadline)
                            .foregroundStyle(.red)
                    }
                }

                Section(header: Text("Repas"), footer: recentFoodsFooter) {
                    TextField("Nom du repas", text: $name)
                    if !recentFoods.isEmpty {
                        LazyVGrid(columns: [GridItem(.adaptive(minimum: 150), spacing: 8)], spacing: 8) {
                            ForEach(recentFoods) { food in
                                Button {
                                    name = food.name
                                    kcalText = String(Int(food.kcal.rounded()))
                                } label: {
                                    Text("\(food.name) · \(Fr.number(food.kcal)) kcal")
                                        .font(.subheadline)
                                        .lineLimit(2)
                                        .multilineTextAlignment(.center)
                                        .frame(maxWidth: .infinity)
                                }
                                .buttonStyle(.bordered)
                                .controlSize(.large)
                            }
                        }
                        .listRowInsets(EdgeInsets(top: 4, leading: 16, bottom: 4, trailing: 16))
                    }
                }

                Section(header: Text("Calories"), footer: caloriesFooter) {
                    HStack {
                        TextField("Ex. 450", text: $kcalText)
                            .keyboardType(.numberPad)
                            .onChange(of: kcalText) { _, newValue in
                                kcalText = newValue.filter { $0.isNumber }
                            }
                        Text("kcal")
                            .foregroundStyle(.secondary)
                    }
                }

                Section("Date") {
                    DatePicker("Date et heure", selection: $date)
                        .datePickerStyle(.compact)
                }
            }
            .navigationTitle("Ajouter un repas")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Annuler") {
                        dismiss()
                    }
                    .disabled(isSaving)
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button {
                        save()
                    } label: {
                        if isSaving {
                            ProgressView()
                        } else {
                            Text("Enregistrer")
                        }
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(!isValid || isSaving)
                }
            }
        }
        .presentationDetents([.medium, .large])
        .presentationDragIndicator(.visible)
    }

    private func save() {
        guard isValid, let kcal else { return }
        isSaving = true
        errorMessage = nil
        Task {
            do {
                try await model.addFood(name: trimmedName, kcal: Double(kcal), date: date)
                dismiss()
            } catch {
                errorMessage = "Impossible d’enregistrer dans Santé. Vérifiez l’autorisation d’écriture dans les Réglages, puis réessayez."
                isSaving = false
            }
        }
    }
}

#Preview {
    let model = AppModel(source: MockDataSource())
    model.authState = .authorized
    let mock = model.source as? MockDataSource
    model.week = mock?.sampleWeek() ?? []
    return QuickAddSheet(model: model, recentFoods: model.recentFoods)
}
