// Keep the server in the user's Mac app, independent of Terminal or a chat session.
import AppKit
import Foundation

let files = FileManager.default
// Three homes for one launcher: a folder named at install time, a copy packed inside the app, or the folder beside the app.
let packed = Bundle.main.bundleURL.appendingPathComponent("Contents/Resources/app")
let shared = files.fileExists(atPath: packed.appendingPathComponent("PUBLIC_EDITION").path)
let linked = Bundle.main.object(forInfoDictionaryKey: "BrainRoot") as? String
let root = shared ? packed : linked.map { URL(fileURLWithPath: $0) } ?? Bundle.main.bundleURL.deletingLastPathComponent()
let engine = root.appendingPathComponent("app.py")
let python = shared ? Bundle.main.bundleURL.appendingPathComponent("Contents/Resources/python/bin/python3.14")
                    : root.appendingPathComponent(".venv/bin/python3")
// A shared copy keeps its book in the person's own Library, never inside the app.
let book = files.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/Brain trading/state")
let form = root.appendingPathComponent("web/connect.html")
// Two lines in this file (ubuntu@address, then the key file) mean the app lives on that server: this Mac only opens an encrypted tunnel
// and never starts its own copy, so one set of books is never traded from two places. Take the file away to use this Mac again.
let place = files.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/Brain trading/server.txt")
let server: [String]? = {
    guard !shared, let text = try? String(contentsOf: place, encoding: .utf8) else { return nil }
    let lines = text.split(separator: "\n").map { $0.trimmingCharacters(in: .whitespaces) }
    guard lines.count >= 2, lines[0].range(of: "^[a-z_][a-z0-9_-]*@[0-9A-Za-z][0-9A-Za-z.-]*$", options: .regularExpression) != nil,
          lines[1].hasPrefix("/") else { return [] }
    return lines
}()
let connect = URL(string: "http://127.0.0.1:18419/connect")!
let invest = URL(string: "http://127.0.0.1:18419/invest")!
let week = URL(string: "http://127.0.0.1:18419/week")!
let account = URL(string: "http://127.0.0.1:18419/account")!
let observationURL = URL(string: "http://127.0.0.1:18419/observe")!
let market = URL(string: "http://127.0.0.1:18419/market")!
let home = URL(string: "http://127.0.0.1:18419/#home")!

if CommandLine.arguments.contains("--check") {
    if let server {
        let ok = server.count >= 2 && files.isReadableFile(atPath: server[1])
        print(ok ? "Launcher OK (server)" : "Server address or key is missing")
        exit(ok ? 0 : 1)
    }
    let ok = files.isExecutableFile(atPath: python.path) && files.isReadableFile(atPath: engine.path)
        && files.isReadableFile(atPath: form.path)
    print(ok ? "Launcher OK" : "Missing local engine or Python environment")
    exit(ok ? 0 : 1)
}

final class DirectOnly: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

@MainActor
final class Launcher: NSObject, NSApplicationDelegate {
    private let client = URLSession(configuration: .ephemeral, delegate: DirectOnly(), delegateQueue: .main)
    private let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    private var child: Process?
    private var opening = false
    private var leaving = false
    private var target = CommandLine.arguments.contains("--observe") ? observationURL :
        CommandLine.arguments.contains("--week") ? week :
                         CommandLine.arguments.contains("--market") ? market :
                         (CommandLine.arguments.contains("--invest") ? invest :
                         (CommandLine.arguments.contains("--connect") ? connect : home))
    private var deadline: Date = .distantPast

    func applicationDidFinishLaunching(_ notification: Notification) {
        item.button?.title = "BT"
        item.button?.toolTip = "Brain trading"
        let menu = NSMenu()
        func option(_ title: String, _ action: Selector) {
            menu.addItem(withTitle: title, action: action, keyEquivalent: "").target = self
        }
        option("내 모의 계좌", #selector(openPractice))
        option("7일 자동 모의투자", #selector(openWeek))
        option("초파리 관찰실", #selector(openObserve))
        option("실제 시세 모의투자", #selector(openMarket))
        option("1만 원 자동투자", #selector(openInvestment))
        option("토스증권 API 키 입력", #selector(openAccount))
        option("브레인 트레이딩 열기", #selector(openHome))
        menu.addItem(.separator())
        option(server != nil ? "이 창구 닫기 (서버는 계속 돕니다)" : "브레인 트레이딩 종료", #selector(quit))
        item.menu = menu
        show(target)
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if !opening { openHome() }
        return true
    }

    @objc func openHome() { show(home) }
    @objc func openAccount() { show(connect) }
    @objc func openInvestment() { show(invest) }
    @objc func openWeek() { show(week) }
    @objc func openPractice() { show(account) }
    @objc func openObserve() { show(observationURL) }
    @objc func openMarket() { show(market) }
    @objc func quit() { NSApp.terminate(nil) }

    func applicationWillTerminate(_ notification: Notification) {
        leaving = true
        // Never stop a server started separately by the user.
        if let child, child.isRunning { child.terminate() }
    }

    private func fail(_ message: String) {
        let alert = NSAlert()
        alert.messageText = "Brain trading"
        alert.informativeText = message
        NSApp.activate(ignoringOtherApps: true)
        alert.runModal()
        opening = false
        if child?.isRunning != true { quit() }
    }

    private func show(_ url: URL) {
        target = url
        guard !opening else { return }
        if let server, server.count < 2 || !files.isReadableFile(atPath: server[1]) {
            fail("서버 주소나 접속 열쇠를 찾지 못했습니다. 아래 파일을 확인해 주세요.\n\n" + place.path)
            return
        }
        guard server != nil || files.isReadableFile(atPath: form.path) && files.isReadableFile(atPath: engine.path) else {
            fail(shared ? "앱 파일이 빠져 있습니다. 설치 파일에서 다시 응용 프로그램 폴더로 옮겨 주세요." :
                 "앱이 쓰는 폴더를 읽지 못했습니다. 시스템 설정 → 개인정보 보호 및 보안 → 파일 및 폴더에서 Brain trading의 ‘문서 폴더’를 켜 주세요. 폴더를 옮겼다면 원래 자리로 돌려놓아 주세요.\n\n" + root.path)
            return
        }
        opening = true
        deadline = Date().addingTimeInterval(150)
        probe(startIfNeeded: true)
    }

    private func make() -> Process {
        let process = Process()
        if let server {
            process.executableURL = URL(fileURLWithPath: "/usr/bin/ssh")
            process.arguments = ["-N", "-L", "127.0.0.1:18419:127.0.0.1:18419", "-i", server[1], "-o", "IdentitiesOnly=yes",
                                 "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", "ExitOnForwardFailure=yes",
                                 "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3", server[0]]
            // Sleep or a lost network ends the tunnel; bring it back so an open page works again.
            process.terminationHandler = { _ in DispatchQueue.main.asyncAfter(deadline: .now() + 5) { MainActor.assumeIsolated { self.again() } } }
        } else {
            process.executableURL = python
            process.currentDirectoryURL = root
            process.arguments = shared ? ["-B", "-E", "-s", engine.path, "--state-dir", book.path] : [engine.path]
        }
        process.standardInput = FileHandle.nullDevice
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        return process
    }

    private func again() {
        guard server != nil, !leaving, !opening, child?.isRunning != true else { return }
        let process = make()
        if (try? process.run()) != nil { child = process }
    }

    private func probe(startIfNeeded: Bool) {
        let request = URLRequest(url: week, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 1.5)
        client.dataTask(with: request) { data, response, _ in
            DispatchQueue.main.async { [self] in
                if let response {
                    // Only open our own page. Never follow redirects or submit credentials here.
                    guard response.url == week, (response as? HTTPURLResponse)?.statusCode == 200,
                          let data, server != nil ? String(decoding: data, as: UTF8.self).contains("· Brain trading</title>")
                              : data == (try? Data(contentsOf: root.appendingPathComponent("web/week.html"))) else {
                        fail("다른 앱 또는 이전 버전이 18419 포트를 사용하고 있습니다. 해당 앱을 확인해 주세요.")
                        return
                    }
                    opening = false
                    if !NSWorkspace.shared.open(target) {
                        fail("기본 브라우저에서 \(target.absoluteString) 를 열어 주세요.")
                    } else if child == nil {
                        quit()
                    }
                    return
                }
                if startIfNeeded && child?.isRunning != true {
                    let process = make()
                    do {
                        try process.run()
                        child = process
                    } catch {
                        fail("실행 환경을 찾지 못했습니다. 프로젝트 폴더의 ‘브레인 트레이딩 실행.command’로 초기 설정을 진행해 주세요.")
                        return
                    }
                }
                guard child?.isRunning == true, Date() < deadline else {
                    fail(server != nil ? "서버에 닿지 못했습니다. 인터넷 연결을 확인하고 다시 열어 주세요. 이 Mac의 연결과 상관없이 서버의 앱은 따로 돕니다." :
                         "서버를 시작하지 못했습니다. 문서 폴더 접근 권한과 ‘브레인 트레이딩 실행.command’의 실행 결과를 확인해 주세요.")
                    return
                }
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) { self.probe(startIfNeeded: false) }
            }
        }.resume()
    }
}

MainActor.assumeIsolated {
    let app = NSApplication.shared
    let launcher = Launcher()
    app.delegate = launcher
    withExtendedLifetime(launcher) { app.run() }
}
