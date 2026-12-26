//
//  MockDataSource.swift
//  Cuisine
//
//  Drives the UI when HealthKit is unavailable — the iOS simulator and
//  SwiftUI previews. HealthKit does not exist in the simulator, so without
//  this the app would show nothing but empty states there. Data is a
//  deterministic week of a cyclist; foods added through quick-add are kept
//  in memory so the Today screen reacts to writes during a demo.
//

import Foundation

final class MockDataSource: HealthDataSource {
    private var addedFoods: [FoodEntry] = []

    func currentAuthState() async -> AuthState { .authorized }

    func requestAuthorization() async -> AuthState { .authorized }

    func fetchSummaries(lastDays: Int) async throws -> [DaySummary] {
        sampleWeek(lastDays: lastDays)
    }

    func saveFood(name: String, kcal: Double, date: Date) async throws {
        addedFoods.append(FoodEntry(name: name, kcal: kcal, date: date))
    }

    /// Synchronous so previews can seed an AppModel without awaiting.
    func sampleWeek(lastDays: Int = 7) -> [DaySummary] {
        let calendar = Calendar.current
        let today = calendar.startOfDay(for: Date())
        var days: [DaySummary] = []
        for offset in 0..<lastDays {
            guard let day = calendar.date(byAdding: .day, value: offset - (lastDays - 1), to: today)
            else { continue }
            days.append(makeDay(for: day))
        }
        return days
    }

    private func makeDay(for day: Date) -> DaySummary {
        let calendar = Calendar.current
        let weekday = calendar.component(.weekday, from: day) // 1 = Sunday
        let isToday = calendar.isDate(day, inSameDayAs: Date())

        var active = 180 + Double(weekday * 53 % 220)
        let basal = 1_480 + Double(weekday * 17 % 90)
        var workouts: [WorkoutEntry] = []

        // A plausible training week for the cycling coach this app belongs to.
        switch weekday {
        case 2: // Monday
            workouts.append(workout("Vélo", "bicycle", day, hour: 18, minute: 30, minutes: 45, kcal: 320))
            active += 320
        case 4: // Wednesday
            workouts.append(workout("Course à pied", "figure.run", day, hour: 7, minute: 15, minutes: 32, kcal: 290))
            active += 290
        case 6: // Friday
            workouts.append(workout("Vélo", "bicycle", day, hour: 18, minute: 0, minutes: 75, kcal: 540))
            active += 540
        case 7: // Saturday
            workouts.append(workout("Randonnée", "figure.walk", day, hour: 9, minute: 30, minutes: 150, kcal: 620))
            active += 620
        default:
            break
        }

        var foods = [
            FoodEntry(name: "Porridge aux fruits rouges", kcal: 340, date: at(day, hour: 7, minute: 45)),
            FoodEntry(name: "Salade de pâtes au thon", kcal: 640, date: at(day, hour: 12, minute: 30)),
        ]
        if weekday != 1 {
            foods.append(FoodEntry(name: "Saumon, riz et brocoli", kcal: 780, date: at(day, hour: 19, minute: 45)))
        }
        if isToday {
            foods.append(FoodEntry(name: "Yaourt et granola", kcal: 210, date: at(day, hour: 16, minute: 15)))
        }
        foods.append(contentsOf: addedFoods.filter { calendar.isDate($0.date, inSameDayAs: day) })
        foods.sort { $0.date < $1.date }

        return DaySummary(
            date: day,
            eatenKcal: foods.reduce(0) { $0 + $1.kcal },
            activeKcal: active,
            basalKcal: basal,
            foods: foods,
            workouts: workouts
        )
    }

    private func workout(_ name: String, _ symbol: String, _ day: Date,
                         hour: Int, minute: Int, minutes: Int, kcal: Double) -> WorkoutEntry {
        WorkoutEntry(
            typeName: name,
            symbol: symbol,
            startDate: at(day, hour: hour, minute: minute),
            duration: TimeInterval(minutes * 60),
            activeKcal: kcal
        )
    }

    private func at(_ day: Date, hour: Int, minute: Int) -> Date {
        Calendar.current.date(bySettingHour: hour, minute: minute, second: 0, of: day) ?? day
    }
}
