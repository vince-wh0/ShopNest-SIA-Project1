# ShopNest verification record

Run against the working tree based on `6fa872ed6f97123dd93c3023a7286764a5c456ad`. The changes were uncommitted when checked. [Raw output](results.txt) records runtimes, local test names, contract examples and Compose results. [Commands](../README.md) reproduce the checks using isolated fictional data.

| Case | Fixture and acceptance criterion | Observed |
| --- | --- | --- |
| TC01 | Reserve SN-001, retry the request, then send matching payment. One hold, ledger effect and notice. | Pass. Creation returned 201, replay returned the same order with 200, then one ledger row and one notification. |
| TC02 | Two buyers race for one unit. Only one can reserve it. | Pass. One 201 and one 409, with zero remaining. |
| TC03 | Repeat both the event and the provider payment ID. No second posting. | Pass. Both replays returned DUPLICATE. One notice and one ledger entry. |
| TC04 | Reject invalid HMAC, review a mismatched amount. | Pass. HTTP 401 for bad signature. Valid wrong amount led to review with no ledger or outbox record. Separate currency test also passed. |
| TC05 | Advance time 121 seconds and submit late payment. | Pass. Stock returned once, payment sent to review, no fulfillment. |
| TC06 | Interrupt publishing at payment intake. Recover without losing the event. | Pass. Local restart drained once. With RabbitMQ stopped the Compose payment stayed recorded and the order pending. Restart advanced it once. |
| TC07 | Disable the notification sink while delivering confirmation. | Pass. Attempts increased, confirmation persisted and recovery recorded one notification. |
| TC08 | Read as another buyer, then send an older carrier sequence. | Pass. HTTP 404 and no owner details. Delivery did not regress. Cross-seller dispatch was blocked. |
| TC09 | Pay 100000 centavos at the fictional 10% rate. | Pass. Commission 10000 plus seller share 90000 equaled gross. |
| BR-03/04 | Replay approval, try self-approval and approve a correction with a separate officer. | Pass. Self-approval returned 403. Replay kept the same payout reference. The adjustment changed the balance without rewriting gross or the original split. |

## Other checks

- All 20 Python integration tests passed. A migration check on a temporary copy of the supplied database read two orders and one ledger entry. The supplied database was left intact.
- The optional contract check validated the create-order body and result, payment fixture and all three event payloads. Frontend dependency installation, lint and TypeScript/Vite production build passed.
- Twenty signed HTTP fixtures per profile gave p95 of 3.72 ms on SQLite and 42.27 ms on Compose. The measurement ends at the verified HTTP response. It excludes a live payment provider and subsequent asynchronous confirmation. All 20 Compose orders subsequently confirmed with one notice each.
- Browser checks covered payment, seller dispatch and delivery, payout approval, mismatch review, and the change from verified to confirmed through Compose. Each portal fit a 320 CSS pixel viewport with table overflow contained locally. Escape closed checkout and returned focus to Buy now. The visual detector flagged Inter as common. The existing Inter and Instrument Serif pairing was retained.

## Browser evidence

The [buyer history](buyer.png), [seller queue](seller.png), [Operations trace](operations.png) and [Finance ledger](finance.png) show a classroom transaction. The [mobile checkout](checkout.png) shows a separate simulated purchase. References and identities are synthetic.

## Pilot decision

The classroom proof of concept passed the fixture checks. **No-go for a real pilot** under Section 9.7 until provider sandbox verification, operational review and human sign-off. No sandbox credentials, real transfers, provider verification or independent human approval were used.
