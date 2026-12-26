//
//  HealthKitDataSource.swift
//  Cuisine
//
//  The real data source: reads dietary energy, active and basal energy and
//  workouts from HealthKit, and writes quick-add meals back as
//  dietaryEnergyConsumed samples.
//

import Foundation
@preconcurrency import HealthKit

final class HealthKitDataSource: HealthDataSource {
    /// Metadata key carrying the food name on samples this app writes. Our own
    /// key (rather than a system one) guarantees the round-trip: samples
    /// written by other apps simply read back as "Repas".
    static let foodNameMetadataKey = "org.cyclingcoach.Cuisine.foodName"

    private let store = HKHealthStore()

    private var energyType: HKQuantityType {
        HKQuantityType.quantityType(forIdentifier: .dietaryEnergyConsumed)!
    }

    private var activeType: HKQuantityType {
        HKQuantityType.quantityType(forIdentifier: .activeEnergyBurned)!
    }

    private var basalType: HKQuantityType {
        HKQuantityType.quantityType(forIdentifier: .basalEnergyBurned)!
    }

    // MARK: Authorization

    func currentAuthState() async -> AuthState {
        guard HKHealthStore.isHealthDataAvailable() else { return .denied }
        switch store.authorizationStatus(for: energyType) {
        case .notDetermined:
            return .notDetermined
        case .sharingDenied:
            return .denied
        case .sharingAuthorized:
            return .authorized
        @unknown default:
            return .notDetermined
        }
    }

    func requestAuthorization() async -> AuthState {
        // HealthKit read permission is silent: a denied read leaves queries
        // returning empty results with no error, so the only status we can
        // observe is the write one. The UI treats empty reads as empty days.
        let read: Set<HKObjectType> = [energyType, activeType, basalType, HKObjectType.workoutType()]
        let write: Set<HKSampleType> = [energyType]
        let store = self.store
        _ = await withCheckedContinuation { (continuation: CheckedContinuation<Bool, Never>) in
            store.requestAuthorization(toShare: write, read: read) { success, _ in
                continuation.resume(returning: success)
            }
        }
        return await currentAuthState()
    }

    // MARK: Reading

    func fetchSummaries(lastDays: Int) async throws -> [DaySummary] {
        let calendar = Calendar.current
        let today = calendar.startOfDay(for: Date())
        guard let start = calendar.date(byAdding: .day, value: -(lastDays - 1), to: today)
        else { return [] }

        let predicate = HKQuery.predicateForSamples(
            withStart: start, end: .distantFuture, options: .strictStartDate)

        async let foodSamples = quantitySamples(of: energyType, predicate: predicate)
        async let activeSamples = quantitySamples(of: activeType, predicate: predicate)
        async let basalSamples = quantitySamples(of: basalType, predicate: predicate)
        async let workoutSamples = workouts(predicate: predicate)

        var buckets: [Date: DayBucket] = [:]
        for offset in 0..<lastDays {
            if let day = calendar.date(byAdding: .day, value: offset, to: start) {
                buckets[day] = DayBucket(date: day)
            }
        }

        for sample in try await foodSamples {
            guard let bucket = buckets[calendar.startOfDay(for: sample.startDate)] else { continue }
            let kcal = sample.quantity.doubleValue(for: .kilocalorie())
            bucket.eaten += kcal
            let name = (sample.metadata?[Self.foodNameMetadataKey] as? String) ?? "Repas"
            bucket.foods.append(FoodEntry(name: name, kcal: kcal, date: sample.startDate))
        }
        for sample in try await activeSamples {
            buckets[calendar.startOfDay(for: sample.startDate)]?.active +=
                sample.quantity.doubleValue(for: .kilocalorie())
        }
        for sample in try await basalSamples {
            buckets[calendar.startOfDay(for: sample.startDate)]?.basal +=
                sample.quantity.doubleValue(for: .kilocalorie())
        }
        for workout in try await workoutSamples {
            guard let bucket = buckets[calendar.startOfDay(for: workout.startDate)] else { continue }
            bucket.workouts.append(WorkoutEntry(
                typeName: Self.name(for: workout.workoutActivityType),
                symbol: Self.symbol(for: workout.workoutActivityType),
                startDate: workout.startDate,
                duration: workout.duration,
                activeKcal: workout.totalEnergyBurned?.doubleValue(for: .kilocalorie())
            ))
        }

        return buckets.values.sorted { $0.date < $1.date }.map { bucket in
            DaySummary(
                date: bucket.date,
                eatenKcal: bucket.eaten,
                activeKcal: bucket.active,
                basalKcal: bucket.basal,
                foods: bucket.foods.sorted { $0.date < $1.date },
                workouts: bucket.workouts.sorted { $0.startDate < $1.startDate }
            )
        }
    }

    // MARK: Writing

    func saveFood(name: String, kcal: Double, date: Date) async throws {
        let sample = HKQuantitySample(
            type: energyType,
            quantity: HKQuantity(unit: .kilocalorie(), doubleValue: kcal),
            start: date,
            end: date,
            metadata: [Self.foodNameMetadataKey: name]
        )
        let store = self.store
        try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<Void, Error>) in
            store.save(sample) { success, error in
                if let error {
                    continuation.resume(throwing: error)
                } else if success {
                    continuation.resume()
                } else {
                    continuation.resume(throwing: HealthDataError.saveFailed)
                }
            }
        }
    }

    // MARK: Query wrappers

    private func quantitySamples(of type: HKQuantityType, predicate: NSPredicate)
        async throws -> [HKQuantitySample]
    {
        let store = self.store
        return try await withCheckedThrowingContinuation { continuation in
            let query = HKSampleQuery(
                sampleType: type,
                predicate: predicate,
                limit: HKObjectQueryNoLimit,
                sortDescriptors: [NSSortDescriptor(key: HKSampleSortIdentifierStartDate, ascending: true)]
            ) { _, samples, error in
                if let error {
                    continuation.resume(throwing: error)
                } else {
                    continuation.resume(returning: (samples as? [HKQuantitySample]) ?? [])
                }
            }
            store.execute(query)
        }
    }

    private func workouts(predicate: NSPredicate) async throws -> [HKWorkout] {
        let store = self.store
        return try await withCheckedThrowingContinuation { continuation in
            let query = HKSampleQuery(
                sampleType: .workoutType(),
                predicate: predicate,
                limit: HKObjectQueryNoLimit,
                sortDescriptors: [NSSortDescriptor(key: HKSampleSortIdentifierStartDate, ascending: true)]
            ) { _, samples, error in
                if let error {
                    continuation.resume(throwing: error)
                } else {
                    continuation.resume(returning: (samples as? [HKWorkout]) ?? [])
                }
            }
            store.execute(query)
        }
    }

    // MARK: Workout display mapping

    /// HealthKit publishes no localized workout names, so the common types are
    /// mapped to French here; anything else reads as a generic "Entraînement".
    private static func name(for type: HKWorkoutActivityType) -> String {
        switch type {
        case .cycling: "Vélo"
        case .running: "Course à pied"
        case .walking: "Marche"
        case .hiking: "Randonnée"
        case .swimming: "Natation"
        case .highIntensityIntervalTraining: "HIIT"
        case .traditionalStrengthTraining, .functionalStrengthTraining: "Musculation"
        case .yoga: "Yoga"
        case .pilates: "Pilates"
        case .rowing: "Rameur"
        case .elliptical: "Elliptique"
        case .dance: "Danse"
        default: "Entraînement"
        }
    }

    private static func symbol(for type: HKWorkoutActivityType) -> String {
        switch type {
        case .cycling: "bicycle"
        case .running: "figure.run"
        case .walking, .hiking: "figure.walk"
        case .swimming: "figure.pool.swim"
        case .highIntensityIntervalTraining: "bolt.heart.fill"
        case .traditionalStrengthTraining, .functionalStrengthTraining: "dumbbell.fill"
        case .yoga, .pilates: "figure.yoga"
        default: "figure.run"
        }
    }
}

/// Errors this source raises itself (HealthKit errors pass through untouched).
enum HealthDataError: LocalizedError {
    case saveFailed

    var errorDescription: String? {
        switch self {
        case .saveFailed:
            "L’enregistrement dans Santé a échoué."
        }
    }
}

/// Mutable accumulator for one day while samples stream in.
private final class DayBucket {
    let date: Date
    var eaten = 0.0
    var active = 0.0
    var basal = 0.0
    var foods: [FoodEntry] = []
    var workouts: [WorkoutEntry] = []

    init(date: Date) {
        self.date = date
    }
}
