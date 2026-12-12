import SwiftUI

@main
struct ChangelogApp: App {
  var body: some Scene {
    WindowGroup {
      Text("Hello, Changelog")
        .safeAreaInset(edge: .bottom) {
          let version =
            Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString")
            as? String
          let build = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String
          if let version, let build {
            Text("Version \(version) (\(build))")
              .font(.footnote)
              .foregroundStyle(.secondary)
              .padding()
          }
        }
    }
  }
}
