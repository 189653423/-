// Run only in an owner-authorized, correctly provisioned iOS test app.
// This is an XCTest source file, not a standalone Xcode project.
import XCTest
import Foundation
import Security
import CloudKit
import StoreKit
import DeviceCheck

final class NativeServicesTests: XCTestCase {
    private var env: [String: String] { ProcessInfo.processInfo.environment }

    private func query(_ id: String) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: "dev.idroid.phase7.probe." + id,
         kSecAttrAccount as String: "synthetic-test"]
    }

    private func read(_ q: [String: Any]) -> (OSStatus, Data?) {
        var request = q
        request[kSecReturnData as String] = true
        request[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: CFTypeRef?
        let status = SecItemCopyMatching(request as CFDictionary, &result)
        return (status, result as? Data)
    }

    func testKeychainCRUD() throws {
        let q = query(UUID().uuidString)
        var add = q
        let before = Data(UUID().uuidString.utf8)
        let after = Data(UUID().uuidString.utf8)
        add[kSecValueData as String] = before
        add[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        XCTAssertEqual(read(q).0, errSecItemNotFound)
        let status = SecItemAdd(add as CFDictionary, nil)
        XCTAssertEqual(status, errSecSuccess)
        guard status == errSecSuccess else { return }
        defer { SecItemDelete(q as CFDictionary) }
        XCTAssertEqual(SecItemAdd(add as CFDictionary, nil), errSecDuplicateItem)
        XCTAssertEqual(read(q).1, before)
        XCTAssertEqual(SecItemUpdate(q as CFDictionary,
            [kSecValueData as String: after] as CFDictionary), errSecSuccess)
        XCTAssertEqual(read(q).1, after)
        XCTAssertEqual(SecItemDelete(q as CFDictionary), errSecSuccess)
        XCTAssertEqual(read(q).0, errSecItemNotFound)
    }

    func testUnentitledGroupIsRejected() throws {
        // Supply a known, owner-created second test target's access group,
        // absent from this target's signed entitlements. Never use Apple groups.
        guard let group = env["IDROID_FOREIGN_TEST_GROUP"], !group.isEmpty else {
            throw XCTSkip("requires a separately provisioned test target")
        }
        var q = query(UUID().uuidString)
        q[kSecAttrAccessGroup as String] = group
        var add = q
        add[kSecValueData as String] = Data("synthetic".utf8)
        let status = SecItemAdd(add as CFDictionary, nil)
        if status == errSecSuccess { SecItemDelete(q as CFDictionary) }
        XCTAssertEqual(status, errSecMissingEntitlement)
    }

    func testPersistenceSeedOrVerify() throws {
        // Select this test alone, run seed, restart the guest, run verify.
        // Nonce is a PUBLIC synthetic UUID, never a password or session token.
        guard let nonce = env["IDROID_PERSIST_NONCE"], UUID(uuidString: nonce) != nil,
              let mode = env["IDROID_PERSIST_MODE"], ["seed", "verify"].contains(mode) else {
            throw XCTSkip("requires explicit seed/reboot/verify protocol")
        }
        let q = query(nonce)
        let value = Data(nonce.utf8)
        if mode == "seed" {
            XCTAssertEqual(read(q).0, errSecItemNotFound)
            var add = q
            add[kSecValueData as String] = value
            add[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
            XCTAssertEqual(SecItemAdd(add as CFDictionary, nil), errSecSuccess)
        } else {
            let (status, actual) = read(q)
            XCTAssertEqual(status, errSecSuccess)
            XCTAssertEqual(actual, value)
            XCTAssertEqual(SecItemDelete(q as CFDictionary), errSecSuccess)
        }
    }

    func testCloudKitOwnedContainerRoundTrip() async throws {
        // Explicit opt-in; use a development container owned by the tester,
        // with record type IDroidProbe and string field nonce configured.
        guard env["IDROID_CLOUD_OPT_IN"] == "1",
              let identifier = env["IDROID_CLOUD_TEST_CONTAINER"],
              identifier.hasPrefix("iCloud.") else {
            throw XCTSkip("requires owned, provisioned CloudKit test container and account")
        }
        let container = CKContainer(identifier: identifier)
        let status = try await container.accountStatus()
        XCTAssertEqual(status, .available)
        guard status == .available else { return }
        let db = container.privateCloudDatabase
        let nonce = UUID().uuidString
        let id = CKRecord.ID(recordName: "idroid-probe-" + nonce)
        let record = CKRecord(recordType: "IDroidProbe", recordID: id)
        record["nonce"] = nonce as CKRecordValue
        _ = try await db.save(record)
        do {
            let fetched = try await db.record(for: id)
            XCTAssertEqual(fetched["nonce"] as? String, nonce)
        } catch {
            _ = try? await db.deleteRecord(withID: id)
            throw error
        }
        _ = try await db.deleteRecord(withID: id)
        do {
            _ = try await db.record(for: id)
            XCTFail("deleted synthetic record still exists")
        } catch let error as CKError {
            XCTAssertEqual(error.code, .unknownItem)
        }
    }

    func testStoreKitOwnedProductReadOnly() async throws {
        guard env["IDROID_STORE_OPT_IN"] == "1",
              let id = env["IDROID_STORE_TEST_PRODUCT"], !id.isEmpty else {
            throw XCTSkip("requires an owned App Store Connect test product")
        }
        let products = try await Product.products(for: [id])
        XCTAssertTrue(products.contains { $0.id == id && !$0.displayName.isEmpty })
        // No purchase(), no account credentials, no receipt/key extraction.
        // A local StoreKit configuration is NOT evidence of live App Store access.
    }

    func testReportAttestationCapability() {
        // Diagnostic only: this must not be interpreted as verified Apple hardware.
        let supported = DCAppAttestService.shared.isSupported
        let attachment = XCTAttachment(string: "App Attest API supported: \(supported); no attestation attempted")
        attachment.lifetime = .keepAlways
        add(attachment)
    }
}
