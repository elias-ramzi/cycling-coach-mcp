//
//  HealthDataSource.swift
//  Cuisine
//
//  The seam between the UI and where the data comes from. The app never talks
//  to HealthKit directly: views read DaySummaries from this protocol, so the
//  simulator and SwiftUI previews run on MockDataSource while a device runs on
//  HealthKitDataSource.
//

import Foundation

/// Where the app stands with HealthKit authorization.
enum AuthState: Equatable {
    /// Not checked yet (first frame after launch).
    case unknown
    /// The system permission sheet has never been answered.
    case notDetermined
    /// Read and write access granted.
    case authorized
    /// The user refused; only Settings can change this.
    case denied
}

/// One logged food item, as read back from (or written to) HealthKit.
struct FoodEntry: Identifiable, Equatable {
    let id: UUID
    let name: String
    let kcal: Double
    let date: Date

    init(id: UUID = UUID(), name: String, kcal: Double, date: Date) {
        self.id = id
        self.name = name
        self.kcal = kcal
        self.date = date
    }
}

/// One HKWorkout sample, already mapped to display values so views stay
/// HealthKit-free.
struct WorkoutEntry: Identifiable, Equatable {
    let id: UUID
    let typeName: String
    let symbol: String
    let startDate: Date
    let duration: TimeInterval
    let activeKcal: Double?

    init(id: UUID = UUID(), typeName: String, symbol: String, startDate: Date,
         duration: TimeInterval, activeKcal: Double?) {
        self.id = id
        self.typeName = typeName
        self.symbol = symbol
        self.startDate = startDate
        self.duration = duration
        self.activeKcal = activeKcal
    }
}

/// Everything the Today and History screens show for one calendar day.
struct DaySummary: Identifiable, Equatable {
    /// Start of the day, in the current calendar.
    let date: Date
    let eatenKcal: Double
    let activeKcal: Double
    let basalKcal: Double
    let foods: [FoodEntry]
    let workouts: [WorkoutEntry]

    var id: Date { date }

    /// Active + basal, the two quantities HealthKit separates.
    var burnedKcal: Double { activeKcal + basalKcal }

    /// Burned minus eaten: positive is a deficit, negative an surplus.
    var differenceKcal: Double { burnedKcal - eatenKcal }
}

protocol HealthDataSource {
    /// Current authorization, without showing any system UI.
    func currentAuthState() async -> AuthState

    /// Shows the system HealthKit permission sheet and returns the new state.
    func requestAuthorization() async -> AuthState

    /// Summaries for the last `lastDays` calendar days, oldest first, today last.
    /// Days with no samples are returned with zero values, never omitted.
    func fetchSummaries(lastDays: Int) async throws -> [DaySummary]

    /// Writes one dietaryEnergyConsumed sample; the food name travels in the
    /// sample's metadata so it can be read back later.
    func saveFood(name: String, kcal: Double, date: Date) async throws
}
