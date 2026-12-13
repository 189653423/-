// Public endpoints only. No account login, custom credentials, cookies, or identity overrides.
import Foundation
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif

final class NoRedirect: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}
struct Result: Codable {
    let service: String
    let transport: String
    let httpStatus: Int?
    let errorDomain: String?
    let errorCode: Int?
}
func transport(_ status: Int) -> String {
    // A real HTTP error or redirect still proves transport, not account access.
    (100...599).contains(status) ? "http-response-only" : "invalid-response"
}
@main struct Probe {
    static func main() async {
        if CommandLine.arguments == [CommandLine.arguments[0], "--self-test"] {
            precondition(transport(200) == "http-response-only")
            precondition(transport(302) == "http-response-only")
            precondition(transport(401) == "http-response-only")
            precondition(transport(403) == "http-response-only")
            precondition(transport(503) == "http-response-only")
            precondition(transport(0) == "invalid-response")
            print("PASS: 6 transport classification checks; no network")
            return
        }
        guard CommandLine.arguments == [CommandLine.arguments[0], "--live-public"] else {
            print("Use --live-public for three unauthenticated HTTPS HEAD requests, or --self-test.")
            return
        }
        let config = URLSessionConfiguration.ephemeral
        config.httpCookieStorage = nil
        config.httpShouldSetCookies = false
        config.urlCredentialStorage = nil
        config.urlCache = nil
        config.timeoutIntervalForRequest = 8
        config.timeoutIntervalForResource = 10
        let session = URLSession(configuration: config, delegate: NoRedirect(), delegateQueue: nil)
        defer { session.finishTasksAndInvalidate() }
        let endpoints = [("account", "https://account.apple.com/"),
                         ("store", "https://apps.apple.com/"),
                         ("cloud", "https://www.icloud.com/")]
        for (service, address) in endpoints {
            let url = URL(string: address)!
            var request = URLRequest(url: url)
            request.httpMethod = "HEAD"
            do {
                let (_, response) = try await session.data(for: request)
                guard let http = response as? HTTPURLResponse,
                      http.url?.scheme == "https", http.url?.host == url.host else {
                    print("{\"service\":\"\(service)\",\"transport\":\"invalid-response\"}")
                    continue
                }
                let result = Result(service: service, transport: transport(http.statusCode),
                                    httpStatus: http.statusCode, errorDomain: nil, errorCode: nil)
                print(String(decoding: try JSONEncoder().encode(result), as: UTF8.self))
            } catch {
                let e = error as NSError
                let result = Result(service: service, transport: "failed", httpStatus: nil,
                                    errorDomain: e.domain, errorCode: e.code)
                if let data = try? JSONEncoder().encode(result) {
                    print(String(decoding: data, as: UTF8.self))
                }
            }
        }
        print("Transport diagnostic only; Apple Account, App Store authorization and iCloud are not tested.")
    }
}
