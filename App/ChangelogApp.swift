import SwiftUI

@main
struct ChangelogApp: App {
  var body: some Scene {
    WindowGroup {
      Text("Hello, Changelog")
        .safeAreaInset(edge: .bottom) {
          if let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString")
            as? String,
            let build = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String
          {
            Text("Version \(version) (\(build))")
              .font(.footnote)
              .foregroundStyle(.secondary)
              .padding()
          }
        }
    }
  }
}
