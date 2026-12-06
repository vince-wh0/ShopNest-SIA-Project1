# 15.5. Supplementary Diagrams

This appendix compiles the As-Is and To-Be Entity-Relationship Diagrams (ERDs), Level 1 Data Flow Diagrams (DFDs), the Proposed Cloud Deployment View, and the Local POC Topology. All diagrams are maintained as version-controlled Mermaid sources in `docs/supplementary-diagrams.md` (and may be exported to SVG/PNG or imported into Excalidraw via **Insert → Mermaid to Excalidraw** for editable previews).

| Figure | Diagram Title | Type | Source |
|---|---|---|---|
| **Figure 15.5-1** | As-Is Conceptual ERD | `erDiagram` | `docs/supplementary-diagrams.md` |
| **Figure 15.5-2** | To-Be Logical ERD | `erDiagram` | `docs/supplementary-diagrams.md` |
| **Figure 15.5-3** | As-Is Data Flow Diagram (Level 1) | `flowchart LR` | `docs/supplementary-diagrams.md` |
| **Figure 15.5-4** | To-Be Data Flow Diagram (Level 1) | `flowchart LR` | `docs/supplementary-diagrams.md` |
| **Figure 15.5-5** | Proposed AWS Deployment Architecture | `flowchart TD` | `docs/supplementary-diagrams.md` |
| **Figure 15.5-6** | Local POC Topology (Upgraded 4-Portal POC) | `flowchart TD` | `docs/supplementary-diagrams.md` |

---

## Figure 15.5-1. As-Is Conceptual ERD

In the legacy state, only basic user, product, and order records live in the monolith database. Stock, GCash transfer references, chat tracking updates, and finance payouts are isolated in external tools and matched manually by Operations.

```mermaid
erDiagram
    USER {
        string userId PK
        string role
    }
    ORDER {
        string orderId PK
        string buyerId FK
        string status
    }
    PRODUCT {
        string productId PK
        string sellerId FK
        int price
    }
    SELLER_EXCEL_EXTERNAL {
        string sku
        int manualStock
    }
    GCASH_HISTORY_EXTERNAL {
        string transferRef
        int amount
    }
    MESSENGER_CHAT_EXTERNAL {
        string screenshotProof
        string trackingUpdate
    }
    FINANCE_EXCEL_EXTERNAL {
        string orderRef
        int commission
        int payoutAmount
    }

    USER ||--o{ ORDER : "places"
    ORDER }o--|| PRODUCT : "references"
```

---

## Figure 15.5-2. To-Be Logical ERD

The target data model links Inventory, Orders, Payment/Finance, and Notifications through canonical IDs (`orderId`, `skuId`, `paymentId`, `settlementId`) with integer centavo accounting (`gross = commission + seller_payable`) and dual-approval settlements.

```mermaid
erDiagram
    INVENTORY {
        string sku PK
        string seller_id
        string title
        int unit_centavos
        int available
    }
    ORDERS {
        string id PK
        string buyer
        string idem_key
        string sku FK
        int quantity
        int amount
        float expires_at
        string status
        string shipment_status
        int shipment_sequence
    }
    PAYMENT_EVENTS {
        string event_id PK
        string payment_id UK
        string order_id FK
        int amount
        string currency
        string result
    }
    LEDGER {
        string order_id PK
        string payment_id UK
        int gross
        int commission
        int seller_payable
        string settlement_id FK
    }
    SETTLEMENTS {
        string id PK
        string seller_id
        int total_centavos
        string status
        string requested_by
        string approved_by
        string provider_ref
    }
    EXCEPTIONS {
        string id PK
        string order_id FK
        string payment_id
        string reason
        string status
        string resolved_by
    }
    OUTBOX {
        int id PK
        string event_key UK
        string kind
        string order_id FK
        int attempts
        int delivered
    }
    NOTIFICATIONS {
        string event_key PK
        string order_id FK
        string kind
    }

    INVENTORY ||--o{ ORDERS : "reserves stock"
    ORDERS ||--o{ PAYMENT_EVENTS : "receives"
    ORDERS ||--o| LEDGER : "records"
    PAYMENT_EVENTS ||--o| LEDGER : "verifies"
    SETTLEMENTS ||--o{ LEDGER : "groups payable"
    ORDERS ||--o{ EXCEPTIONS : "flags review"
    ORDERS ||--o{ OUTBOX : "emits"
    OUTBOX ||--o| NOTIFICATIONS : "delivers"
```

---

## Figure 15.5-3. As-Is Data Flow Diagram (Level 1)

```mermaid
flowchart LR
    Buyer(["Buyer"])
    Seller(["Seller"])
    Chat["External Chat (Messenger)"]

    P1(("1. Capture Order\nWeb Storefront"))
    P2(("2. Verify & Coordinate\nOperations Staff"))

    D1[("D1 Legacy DB\nBasic Orders")]
    D2[("Seller Excel\nSKU & Stock")]
    D3[("GCash History\nTransfer Evidence")]
    D4[("D2 Finance Excel\nCommission & Payout")]

    Buyer -->|"places order"| P1
    P1 -->|"save order"| D1
    P1 -->|"order ref"| P2
    Seller -->|"manual stock check"| D2
    D2 -->|"availability"| P2
    D3 -->|"manual check"| P2
    P2 <-->|"proof & tracking"| Chat
    P2 -->|"payout entry"| D4
```

---

## Figure 15.5-4. To-Be Data Flow Diagram (Level 1)

```mermaid
flowchart LR
    User(["Buyer / Seller / Ops / Finance"])
    PayMongo["PayMongo\nSigned Webhook"]
    Carrier["Carrier\nTracking Updates"]
    Channel["SMS / Email / Inbox"]

    P1(("1. Manage Order\nOrder Service"))
    P2(("2. Manage Holds\nInventory Service"))
    P3(("3. Verify Payment & Ledger\nPayment Service"))
    P4(("4. Send Updates\nNotifications Service"))

    D1[("D1 Orders Schema")]
    D2[("D2 Inventory Schema")]
    D3[("D3 Finance Schema\nLedger & Settlements")]
    D4[("D4 Delivery Log\nOutbox & Notifications")]

    User -->|"checkout / dispatch / approve"| P1
    P1 <-->|"atomic reservation"| P2
    P1 <-->|"order state"| D1
    P2 <-->|"stock lock"| D2
    PayMongo -->|"signed callback"| P3
    P3 -->|"ledger entry"| D3
    P3 -->|"PaymentVerified.v1"| P1
    Carrier -->|"tracking status"| P1
    P1 -->|"status event"| P4
    P4 -->|"dedupe & log"| D4
    P4 -->|"status alert"| Channel
```

---

## Figure 15.5-5. Proposed AWS Deployment Architecture

```mermaid
flowchart TD
    Users(["Buyers, Sellers, Ops, Finance & Providers"])
    WAF["AWS WAF + Public ALB (HTTPS)"]
    Gateway["API Gateway (ECS Fargate)"]
    Egress["Controlled Egress (NAT / TLS)"]
    Providers["External Providers (PayMongo, Carrier, SMS/Email)"]

    subgraph Private["Private Service & Data Subnets (1 Region, 2 AZs)"]
        subgraph Services["ECS Fargate Domain Services"]
            Inv["Inventory Service"]
            Ord["Order Service"]
            Pay["Payment Service"]
            Notif["Notifications Service"]
        end

        RDS[("Amazon RDS PostgreSQL\nService-Owned Schemas")]
        MQ[("Amazon MQ\nRabbitMQ Broker")]
        S3[("Private Amazon S3\nImports & Reconciliation")]
    end

    Ops["Operations: Amazon ECR | Secrets Manager | CloudWatch + OpenTelemetry"]

    Users --> WAF --> Gateway
    Gateway --> Inv
    Gateway --> Ord
    Gateway --> Pay
    Gateway --> Notif

    Inv --> RDS
    Ord --> RDS
    Pay --> RDS
    Notif --> RDS

    Ord --> MQ
    Pay --> MQ
    MQ --> Notif

    Pay --> S3
    Services --> Egress --> Providers
```

---

## Figure 15.5-6. Local POC Topology (Upgraded 4-Portal POC)

```mermaid
flowchart TD
    Browser(["Browser Client\nReact + Tailwind SPA (web/dist)"])
    Tests(["Automated Test Suite\ntest_shopnest.py (TC01-TC09)"])

    subgraph LocalHost["Local Runtime (python shopnest.py serve --port 8080)"]
        HTTP["Python ThreadingHTTPServer\nshopnest.py (API + Static SPA)"]

        subgraph Domains["Domain Modules (domain/extensions.py + shopnest.py)"]
            DInv["Inventory & Catalog"]
            DOrd["Orders & Carrier Tracking"]
            DPay["HMAC Webhook, Ledger & Settlements"]
            DLab["Ops Exceptions & Fault Lab"]
        end

        SQLite[("SQLite Database\nshopnest.sqlite3\n(BEGIN IMMEDIATE Row Locking)")]
        Outbox["Transactional Outbox & Drainer\n(Simulated Broker & Retry Sink)"]
    end

    Browser -->|"HTTPS/HTTP /v1/* & Static UI"| HTTP
    Tests -->|"Signed Fixtures & Race Probes"| HTTP
    HTTP --> DInv
    HTTP --> DOrd
    HTTP --> DPay
    HTTP --> DLab

    DInv --> SQLite
    DOrd --> SQLite
    DPay --> SQLite
    DLab --> SQLite
    SQLite --> Outbox
```
