//
//  AppModel.swift
//  Cuisine
//
//  Single observable state object for the app: authorization state, the last
//  seven days of summaries, and the operations the views trigger. All data
//  flows through the HealthDataSource protocol, never HealthKit directly.
//

import Foundation
import Observation

@Observable
final class AppModel {
    let source: any HealthDataSource

    var authState: AuthState = .unknown
    var week: [DaySummary] = []
    var isRefreshing = false
    var lastError: String?

    init(source: any HealthDataSource) {
        self.source = source
    }

    /// Today is always the last element of the week array.
    var today: DaySummary? { week.last }

    /// True when running on MockDataSource (simulator, previews).
    var isMock: Bool { source is MockDataSource }

    /// Distinct recent food names, most recent first, for quick-add suggestions.
    var recentFoods: [FoodEntry] {
        var seen: Set<String> = []
        var result: [FoodEntry] = []
        for day in week.reversed() {
            for food in day.foods.reversed() {
                let key = food.name.lowercased()
                guard !seen.contains(key) else { continue }
                seen.insert(key)
                result.append(food)
                if result.count >= 6 { return result }
            }
        }
        return result
    }

    /// Reads the current authorization and loads data if allowed. Safe to call
    /// on every launch and every return from the background.
    func bootstrap() async {
        authState = await source.currentAuthState()
        if authState == .authorized {
            await refresh()
        }
    }

    /// Shows the system permission sheet, then loads data if granted.
    func requestAuthorization() async {
        authState = await source.requestAuthorization()
        if authState == .authorized {
            await refresh()
        }
    }

    func refresh() async {
        guard authState == .authorized else { return }
        isRefreshing = true
        defer { isRefreshing = false }
        do {
            week = try await source.fetchSummaries(lastDays: 7)
            lastError = nil
        } catch {
            lastError = "Impossible de lire les données Santé. \(error.localizedDescription)"
        }
    }

    func addFood(name: String, kcal: Double, date: Date) async throws {
        try await source.saveFood(name: name, kcal: kcal, date: date)
        await refresh()
    }
}
