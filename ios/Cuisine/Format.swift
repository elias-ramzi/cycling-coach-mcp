//
//  Format.swift
//  Cuisine
//
//  French formatting helpers. The UI copy is French whatever the device
//  region, so every formatter pins the fr_FR locale instead of following the
//  system one.
//

import Foundation
import SwiftUI

enum Fr {
    static let locale = Locale(identifier: "fr_FR")

    /// "1 234" — grouped thousands, no decimals, French separators.
    static func number(_ value: Double) -> String {
        value.formatted(.number.locale(locale).grouping(.automatic).precision(.fractionLength(0)))
    }

    /// "1 234 kcal"
    static func kcal(_ value: Double) -> String {
        "\(number(value)) kcal"
    }

    /// "45 min", "1 h", "1 h 05"
    static func duration(_ seconds: TimeInterval) -> String {
        let total = Int(seconds.rounded())
        let hours = total / 3600
        let minutes = (total % 3600) / 60
        if hours > 0 {
            return minutes > 0 ? "\(hours) h \(String(format: "%02d", minutes))" : "\(hours) h"
        }
        return "\(minutes) min"
    }

    /// "sam. 12 déc."
    static func dayLabel(_ date: Date) -> String {
        date.formatted(.dateTime.locale(locale).weekday(.abbreviated).day().month(.abbreviated))
    }

    /// "12:30"
    static func timeLabel(_ date: Date) -> String {
        date.formatted(.dateTime.locale(locale).hour().minute())
    }
}

enum AppLinks {
    /// Opens this app's page in the system Settings app. HealthKit permissions
    /// themselves live under Réglages › Santé › Accès aux données et appareils;
    /// the copy in the UI tells the user the path.
    static func openSettings() {
        guard let url = URL(string: UIApplication.openSettingsURLString) else { return }
        UIApplication.shared.open(url)
    }
}
