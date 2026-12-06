# 15.3. Additional C4 Diagrams

Editable Mermaid sources for all 8 C4 views (As-Is L1/L2, To-Be L1/L2, three To-Be L3 component diagrams, and the L4 code summary). Each block can be copied directly into Excalidraw (**More Tools → Mermaid to Excalidraw**) to maintain editable `.excalidraw` files and exported previews.

---

## C4 L1 — As-Is System Context

```mermaid
flowchart LR
    Buyer(["Buyer"])
    Seller(["Seller"])
    Ops(["Operations"])
    ShopNest["ShopNest Web Marketplace\n(Legacy Storefront)"]
    GCash["GCash\nManual Transfers"]
    Excel["Seller & Finance Excel\nStock and Ledger"]
    Chat["Messenger\nOrder Coordination"]

    Buyer -->|"places orders"| ShopNest
    Seller -->|"updates listings"| ShopNest
    Ops -->|"reviews orders"| ShopNest
    Ops -->|"manual checks"| GCash
    Ops -->|"manual checks"| Excel
    Ops -->|"manual checks"| Chat
```

---

## C4 L2 — As-Is Containers

```mermaid
flowchart LR
    Users(["Buyer / Seller / Operations\nBrowser Users"])
    subgraph Boundary["ShopNest System Boundary"]
        Mono["Monolithic Web App\nAccounts, Catalog, Search, Orders"]
        DB[("Legacy Database\nUsers, Products, Basic Orders")]
    end
    Ext["GCash / Excel / Messenger\nManual Operations"]

    Users -->|"web"| Mono
    Mono -->|"read / write"| DB
```

---

## C4 L1 — To-Be System Context

```mermaid
flowchart LR
    Buyer(["Buyer"])
    Seller(["Seller"])
    Staff(["Ops / Finance"])
    ShopNest["ShopNest Integrated Marketplace"]
    PayMongo["PayMongo\nCandidate Gateway"]
    Carrier["Carrier\nTracking Service"]
    Msg["SMS / Email\nMessaging Provider"]
    Payout["Payout Provider\nCandidate Platform"]

    Buyer -->|"checkout / status"| ShopNest
    Seller -->|"stock / dispatch"| ShopNest
    Staff -->|"audit / approve"| ShopNest
    ShopNest <-->|"checkout / webhook"| PayMongo
    ShopNest <-->|"tracking update"| Carrier
    ShopNest -->|"delivery request"| Msg
    ShopNest <-->|"payout / result"| Payout
```

---

## C4 L2 — To-Be Containers

```mermaid
flowchart TD
    Portal["Web Portal\nReact + Tailwind SPA"]
    GW["API Gateway\nHTTPS Routing & Auth"]
    MQ["RabbitMQ\nDomain Events"]

    Inv["Inventory Service\nStock & Reservations"]
    Ord["Order Service\nCheckout & Carrier Adapter"]
    Pay["Payment Service\nWebhooks, Ledger & Settlement"]
    Notif["Notifications Service\nAsync Consumer"]

    InvDB[("Inventory Schema\nPostgreSQL / SQLite")]
    OrdDB[("Orders Schema\nPostgreSQL / SQLite")]
    FinDB[("Finance Schema\nPostgreSQL / SQLite")]
    NotifDB[("Notification Schema\nPostgreSQL / SQLite")]

    Portal -->|"HTTPS"| GW
    GW --> Inv
    GW --> Ord
    GW --> Pay
    Ord <-->|"private REST"| Inv
    Ord <-->|"private REST"| Pay

    Inv --> InvDB
    Ord --> OrdDB
    Pay --> FinDB
    Notif --> NotifDB

    Ord -->|"publish"| MQ
    Pay -->|"publish"| MQ
    MQ -->|"consume"| Ord
    MQ -->|"consume"| Notif
```

---

## C4 L3 — Inventory Components

```mermaid
flowchart LR
    OrderSvc["Order Service\n(Private REST)"]
    Expiry["Expiry Schedule\n(Find Stale Holds)"]
    subgraph InvBoundary["Inventory Service Boundary"]
        API["Stock API\nValidate Request"]
        Mgr["Reservation Manager\nHold / Commit / Release"]
        Repo["Stock Repository\nLock + Update Rows"]
        Outbox["Outbox Publisher\nSend Committed Events"]
    end
    DB[("Inventory Schema")]
    MQ["RabbitMQ\nDomain Events"]

    OrderSvc --> API --> Mgr --> Repo --> DB
    Expiry --> Mgr
    Repo --> Outbox --> MQ
```

---

## C4 L3 — Order Components

```mermaid
flowchart LR
    subgraph OrdBoundary["Order Service Boundary"]
        API["Checkout API\nValidate / Dedupe"]
        Coord["Checkout Coordinator\nTrack Saga State"]
        PayHandler["Payment Event Handler\nAdvance Order"]
        ShipHandler["Shipment Handler\nApply Valid Transition"]
    end
    DB[("Orders Schema")]
    Rest["Inventory + Payment\nPrivate REST"]
    MQ["RabbitMQ\nPaymentVerified.v1"]
    Carrier["Carrier Callback\nVia Logistics Adapter"]

    API --> Coord --> DB
    Coord --> Rest
    MQ --> PayHandler --> Coord
    Carrier --> ShipHandler --> DB
```

---

## C4 L3 — Payment Components

```mermaid
flowchart LR
    subgraph PayBoundary["Payment Service Boundary"]
        Adapter["Checkout Adapter\nCreate Hosted Session"]
        Webhook["Webhook Handler\nVerify HMAC Signature"]
        Verify["Verification Service\nMatch Amount / Currency"]
        Ledger["Ledger Writer\nRecord Financial Effect"]
    end
    PayMongo["PayMongo\nHTTPS + Signed Callback"]
    DB[("Finance Schema\nWebhook Inbox / Ledger")]
    Settle["Settlement Worker\nReconcile & Disburse"]

    Adapter --> PayMongo
    PayMongo --> Webhook --> Verify --> Ledger --> DB
    Ledger --> Settle
```

---

## C4 L4 — Code Summary

```mermaid
classDiagram
    class Order {
        +string orderId
        +string status
        +confirmPayment()
        +markFulfillable()
        +cancel()
    }
    class OrderLine {
        +string skuId
        +string sellerId
        +int quantity
        +int unitPriceMinor
    }
    class Reservation {
        +string reservationId
        +float expiresAt
        +commit()
        +release()
    }
    class PaymentAttempt {
        +string paymentId
        +string providerSessionId
        +string providerPaymentId
        +verify()
    }
    class LedgerEntry {
        +string entryType
        +int amountMinor
        +string businessKey
        +string sellerId
    }

    Order "1" --> "1..*" OrderLine
    OrderLine --> Reservation : skuId
    Order "1" --> "0..*" PaymentAttempt : orderId
    PaymentAttempt "1" --> "1..*" LedgerEntry
```
