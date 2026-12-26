//
//  CuisineApp.swift
//  Cuisine
//
//  Entry point. Picks the data source once at launch: HealthKit when the
//  device has it, the mock everywhere else (simulator, previews).
//

import SwiftUI
@preconcurrency import HealthKit

@main
struct CuisineApp: App {
    @State private var model: AppModel

    init() {
        _model = State(wrappedValue: AppModel(source: Self.makeDataSource()))
    }

    private static func makeDataSource() -> any HealthDataSource {
        // The simulator gets the mock unconditionally: recent simulators report
        // HealthKit as available, but without a signed entitlement the store is
        // unusable there, so the demo must not depend on it. On a device, use
        // HealthKit when the hardware has it.
        #if targetEnvironment(simulator)
        return MockDataSource()
        #else
        if HKHealthStore.isHealthDataAvailable() {
            return HealthKitDataSource()
        }
        return MockDataSource()
        #endif
    }

    var body: some Scene {
        WindowGroup {
            ContentView(model: model)
        }
    }
}
