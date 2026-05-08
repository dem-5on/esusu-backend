# eSusu App — Complete Build Guide

> **Purpose:** This document is a complete, step-by-step blueprint for building the eSusu application. It covers every concept, component, flow, decision, and integration needed. No code is included. This document is written so that any developer, team, or AI agent can read it and build the full application from scratch.

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Problem Statement](#2-problem-statement)
3. [Solution](#3-solution)
4. [Core Concepts](#4-core-concepts)
5. [Trust and Safety Mechanisms](#5-trust-and-safety-mechanisms)
6. [Payout Order System](#6-payout-order-system)
7. [Main Components](#7-main-components)
8. [User Flows](#8-user-flows)
9. [Smart Contract Architecture — Celo Blockchain](#9-smart-contract-architecture--celo-blockchain)
10. [MoMo to Celo Bridge — cGHS Flow](#10-momo-to-celo-bridge--cghs-flow)
11. [Tech Stack](#11-tech-stack)
12. [Database Schema](#12-database-schema)
13. [API Endpoints](#13-api-endpoints)
14. [Notification Layer — WhatsApp and Telegram](#14-notification-layer--whatsapp-and-telegram)
15. [Dispute Resolution System](#15-dispute-resolution-system)
16. [Reputation and Trust Score System](#16-reputation-and-trust-score-system)
17. [KYC and Identity Verification](#17-kyc-and-identity-verification)
18. [Revenue Model](#18-revenue-model)
19. [Regulatory Considerations](#19-regulatory-considerations)
20. [Platform Targets](#20-platform-targets)
21. [Build Phases and Roadmap](#21-build-phases-and-roadmap)
22. [Key Decisions and Reasoning](#22-key-decisions-and-reasoning)

---

## 1. Project Overview

**App Name:** eSusu

**What it is:** A digital rotating savings and credit platform (ROSCA) that modernizes trusted community savings circles across Africa and diaspora communities. It allows groups of trusted people to pool money together on a periodic basis, with one member receiving the full pooled amount each round, rotating until every member has received once.

**Platforms:**
- Web application (primary interface — all dashboards and management)
- WhatsApp integration (notifications, reminders, quick actions)

**Core differentiator:** Blockchain-enforced escrow using the Celo network and market-appropriate stable assets or payout rails, eliminating the need for a human administrator to hold funds. The trust problem is solved through a combination of invite-only groups, KYC identity verification, reputation scores, escrow mechanics, and community vouching — not blockchain alone.

---

## 2. Problem Statement

Traditional susu (rotating savings groups) in Ghana and across Africa relies entirely on:
- Direct personal trust between members
- Physical proximity and community accountability
- A human collector or group leader managing funds manually

**Core failures of the traditional system:**

1. **Post-payout abandonment:** Once a member receives their payout, there is no enforceable mechanism to make them continue contributing. They can disappear with no legal or technical recourse.

2. **Distance limitation:** Members must be in the same location or have close relationships, excluding distributed families and diaspora communities.

3. **Tracking and transparency problems:** Manual bookkeeping leads to disputes about who paid, when, and how much.

4. **Treasurer misuse:** A human holding group funds can misappropriate them.

5. **Inclusion barrier:** Young professionals, diaspora communities, and those without existing susu networks cannot easily participate.

**The digital challenge:** Simply moving susu to an app does not solve the core trust problem. A person who receives their payout early can still choose not to contribute — this is a human behavior problem, not just a technical one.

---

## 3. Solution

eSusu solves the trust problem through **five layered mechanisms working together:**

| Layer | Mechanism | What it solves |
|---|---|---|
| Social | Invite-only groups | Only trusted people join |
| Identity | KYC with Ghana Card | Real identity tied to account |
| Financial | Collateral deposit | Skin in the game after payout |
| Technical | Celo smart contract escrow | No human holds the money |
| Reputation | Trust score system | Long-term behavioral accountability |

**The key insight:** eSusu does not replace social trust — it digitizes and enforces it. The group members already trust each other. eSusu provides the infrastructure so that trust is not dependent on proximity or manual record-keeping.

---

## 4. Core Concepts

### What is a Susu / ROSCA?

A Rotating Savings and Credit Association (ROSCA) is a group savings system where:
- A fixed number of members agree to contribute a fixed amount at regular intervals (daily, weekly, monthly)
- The total pooled contribution each round is given to one member
- The rotation continues until every member has received the pool once
- The cycle can then restart

**Example:**
- 10 members each contribute ₵50 per month
- Each month, ₵500 is paid out to one member
- After 10 months, every member has received ₵500
- Every member contributed ₵500 total, so it is a zero-sum savings discipline tool

### Key Terminology

- **Circle / Group:** A single susu group with a defined set of members, contribution rules, and payout order
- **Cycle:** One full rotation where every member receives a payout once
- **Round:** One contribution period (e.g. one month) within a cycle
- **Contribution:** The amount each member pays per round
- **Payout:** The total pooled amount released to the designated member each round
- **Payout Order:** The sequence in which members receive the pooled funds
- **cGHS:** Ghana Cedi stablecoin on the Celo blockchain — 1 cGHS = 1 GHS at all times
- **Escrow:** Smart contract wallet that holds cGHS until payout conditions are met
- **Admin:** The member who created the group. Admin goes last in the payout order by default.

---

## 5. Trust and Safety Mechanisms

### 5.1 Invite-Only Groups

- No public groups. Every member must be explicitly invited by an existing member.
- Invitations follow a **tree structure** rooted at the admin.
- The admin is the only person who can start the invite chain. The admin invites Level 1 members directly — no approval needed for these.
- Every Level 1 member can invite others (Level 2), but those invites require **admin approval** before the person can join.
- Every subsequent level also requires admin approval before joining.
- **Maximum invite depth is 3 levels.** Level 3 members cannot invite anyone further. Any invite attempt beyond Level 3 is rejected.
- Admin approving an invite does NOT make the admin financially liable for that person — approval is a quality gate only.
- Groups can be scoped to: family, coworkers, church members, market traders, friends, alumni, diaspora.
- A member who is not in the group cannot see the group or its activity.
- When sending an invite, the inviter sees a clear warning: **"If this person defaults on their contributions, you are financially responsible for covering their debt."**

### 5.2 KYC — Know Your Customer

- Every user must verify their identity before joining or creating any group.
- Required: Ghana Card (National ID) upload + selfie match verification.
- KYC links a real human identity to every wallet and transaction.
- If a member defaults, the platform has their verified identity on record.
- KYC status is visible to group members (verified badge).

### 5.3 Guarantor Liability System

There is no upfront collateral deposit required from any member. Instead, accountability is enforced through the invite chain.

**Core rule:** The person who invited a member is their **guarantor**. If that member defaults, the guarantor is financially responsible — not the platform, not the rest of the group.

**Liability scope:** Each person is only liable for the person they directly invited. Approving someone's invite does not create liability. Only directly inviting them does.

**Debt recovery mechanism:** The guarantor does not pay out of pocket immediately. Instead, when the guarantor's own payout turn arrives, the owed debt amount is deducted from their payout first. The deduction is capped at **30% of the payout amount per round** — if the debt is large, it is spread across multiple payout rounds until fully recovered.

**Where recovered debt goes:** All deducted amounts flow into the **Group Emergency Fund** — not into the platform's pocket and not redistributed to other members directly.

**Admin liability:** The admin is liable only for the members they directly invited (Level 1). The admin is not liable for members at Level 2, 3, or deeper — even though the admin approved those invites.

### 5.4 Smart Contract Escrow (Celo)

- All contributions go directly into a smart contract deployed on the Celo network.
- No human — including the platform owner — can access or redirect the funds.
- The smart contract enforces the rules: who pays, when, who receives, and what happens on default.
- Payout only happens when the contract validates that all required conditions are met.
- Every transaction is permanently recorded on the Celo blockchain — tamper-proof and publicly auditable.

### 5.5 Community Vouching and Guarantors

- Each member is invited by another verified member who becomes their guarantor.
- The guarantor relationship is recorded on-chain and visible to all group members.
- If a member defaults, the guarantor is notified immediately and the debt is queued for deduction from their next payout.
- The guarantor's trust score is decremented when their invitee defaults.
- This creates a natural incentive to only invite people you genuinely trust — your reputation and payout are on the line.

### 5.6 Group Emergency Fund

- Every group has a shared emergency fund that belongs to the group collectively, not the platform.
- The fund is seeded at cycle start with a small fixed contribution from each member (e.g. ₵5 per member — set by admin when creating the group).
- The fund grows over time as debt recovery deductions flow into it from defaulter situations.
- **Any member can request a withdrawal** from the emergency fund if they need money before their payout turn comes.
- Emergency requests are only valid for categories defined by the admin at group creation (e.g. medical emergency, funeral, business loss). Requests outside these categories are automatically rejected.
- **Approval requirement:** A **2/3 majority vote** of all active group members must approve the request before funds are released. This is not unanimous — one unresponsive member cannot block an urgent request.
- Approved withdrawals are treated as an advance on the member's own payout. The advanced amount is deducted from their payout when their turn comes.
- If the emergency fund balance is insufficient for the requested amount, the request is partially fulfilled or rejected depending on the shortfall.

### 5.7 Reputation Score

- Every user has a trust score built from their contribution history.
- Score increases for: on-time payments, completed cycles, successful invitations.
- Score decreases for: missed payments, defaults, late payments.
- New users start with a neutral score and must build trust over time.
- High-trust users can join larger groups and receive earlier payout positions.

---

## 6. Payout Order System

### Default Order

- Payout order defaults to **order of joining the group**.
- The **admin always goes last** by default. This signals commitment and builds trust with other members.
- If the admin wants to go earlier, all group members must vote and approve it explicitly.

### Reputation-Based Order

- If all members in a group have existing reputation scores, the payout order is sorted by trust score — higher trust receives earlier payout.
- If members are all new (no reputation), the default join-order applies.

### Mutual Swap System

- Any two members can request to swap their payout positions.
- A swap request is sent to the target member. The swap only happens if **both parties explicitly consent**.
- The app must display a clear warning before a member accepts a swap, showing: current position, new position, and how many additional months they will wait.
- There is no money involved in swaps — it is purely a mutual agreement.
- Swaps are recorded on-chain for transparency.
- **No pressure protection:** The UI must make it clear that swapping is entirely voluntary. The accept button must require a deliberate confirmation step, not a single tap.

---

## 7. Main Components

The application is composed of eight main components:

### 7.1 Auth and Identity Module
- Phone number-based registration
- OTP verification (SMS)
- Password
- KYC flow: Ghana Card upload + selfie match
- Biometric/Face ID login support (optional, Phase 2)
- Session management and JWT tokens

### 7.2 Group Management Module
- Create a circle (set name, description, photo, rules)
- Set contribution amount, frequency (daily/weekly/monthly), and currency (GHS via cGHS)
- Set cycle length (number of members)
- Configure payout order (join order, reputation order, or manual)
- Set emergency fund seed amount per member (e.g. ₵5)
- Define allowed emergency fund request categories (e.g. medical, funeral, business loss)
- Invite Level 1 members directly (no approval needed)
- Approve or reject invite requests from Level 1, 2, and 3 members
- Enforce maximum invite depth of 3 levels — system rejects invites beyond this
- Member acceptance and onboarding into group
- Group settings edit (before cycle starts)
- Admin controls: kick member, pause group, end cycle
- Emergency fund request management: view pending requests, vote outcome tracking

### 7.3 Contribution Engine
- Automated MoMo debit requests on contribution due date
- Manual contribution option
- Contribution reminders (72 hours, 24 hours, 2 hours before due)
- Payment confirmation and on-chain recording
- Missed payment detection
- Fixed 24-hour payment window plus 12-hour grace period
- 10% late penalty for returning defaulters after grace period

### 7.4 Payout System
- Smart contract validates all contribution conditions before releasing payout
- Payout is released in cGHS to recipient's Celo wallet
- Kotani Pay off-ramp converts cGHS back to GHS and sends to recipient's MoMo number
- Payout confirmation notification sent to recipient and group
- Payout receipt stored on Celo chain
- Payout order advances to next member automatically

### 7.5 Trust and Reputation System
- Trust score calculated per user across all groups
- Score components: payment timeliness, cycle completion rate, default history, invitation quality
- Score displayed on user profile (visible to group members)
- Score used to determine payout order eligibility and group access levels

### 7.6 Notification Layer
- In-app push notifications
- WhatsApp Business API messages (reminders, alerts, confirmations)
- Telegram Bot messages (same as WhatsApp)
- Notification types: contribution due, payment confirmed, payout released, missed payment, swap request, group invite, cycle complete

### 7.7 Dispute Resolution Module
- Any member can raise a dispute against another member or against a transaction
- Disputes are flagged in the group dashboard
- Group admin receives dispute notification
- Platform-level arbitration panel for escalated disputes
- Dispute resolution timeline: 72 hours for admin resolution, escalates to platform after that
- Outcome options: payment reversal, penalty application, member removal, group dissolution

### 7.8 Dashboard
- Member view: personal contribution history, payout position, group progress, upcoming due dates, wallet balance
- Admin view: all of the above plus member payment status, group settings, payout queue management, dispute log
- Group view: visual cycle progress showing who has received, who hasn't, who is next, and the full member list with payment status

---

## 8. User Flows

### 8.1 Onboarding and KYC Flow

**New User Path:**
1. User opens app and sees splash screen with logo and tagline
2. User selects "Register"
3. User enters full name, email address,phone number, and password / login with google
4. System sends OTP to phone number via SMS
5. User enters OTP to verify phone number
6. User reaches Home Dashboard

**Existing User Path:**
1. User opens app and sees splash screen
2. User selects "Login"
3. User enters email and password
4. System authenticates — if successful, user reaches Home Dashboard
5. If password is wrong, user can retry or initiate password reset via OTP

### 8.2 Group Creation Flow

**Group Setup Phase:**
1. User taps "Create Circle" on Home Dashboard
2. User enters group name, description, and optional group photo
3. User sets contribution rules: amount (in GHS), frequency (daily/weekly/monthly), currency
4. User sets cycle length (total number of members in the group)
5. User sets payout order (default: order of joining; admin goes last)
6. User reviews all group settings
7. User can go back to edit any setting
8. User confirms and creates the group
9. System generates a unique invite link for the group

**Member Invitation Phase:**
1. Admin sends invite link to trusted contacts via WhatsApp, Telegram, or direct share
2. Invited member receives link, opens it, and sees group details
3. Member taps "Accept" or "Decline"
4. If user has an account and accepts: member joins group and appears in member list with their payout position
5. IF user dont have account but accepts they are redirected to the signup page to creat an account, login.
6. If declined or expired: admin can re-send invite to same or different person
7. System checks if all required member slots are filled
8. When all members have joined, admin can start the cycle
9. Cycle start locks group settings — no more members can join or leave
NOTE: Untill all memebers join the cycle dont start

### 8.3 Contribution and Payout Flow

**Position Management (before cycle starts):**
1. Any member can send a swap request to another member
2. Target member receives notification of swap request with full details
3. Target member sees their current position, the requesting member's position, and what changes
4. If target member accepts: positions are swapped and recorded
5. If target member declines: positions remain unchanged

**Contribution Collection (each round):**
1. Cycle starts — contribution due dates are set for all members
2. System sends reminders at 72 hours, 24 hours, and 2 hours before due date via WhatsApp, in-app and SMS
3. Member receives reminder and taps "Pay Now"
4. System triggers MoMo debit request for contribution amount
5. Member approves payment on their phone via USSD prompt or push notification
6. If payment succeeds: recorded on Celo chain, member marked as paid for this round
7. If payment fails: system retries and sends failure notification to member
8. After the 24-hour payment window plus 12-hour grace period: missed payment triggers defaulter logic

**Escrow and Payout:**
1. When all members have paid (or grace period has passed and penalties applied): funds are validated
2. Smart contract checks all payout conditions are met
3. If conditions are met: cGHS is released to the next member in payout order
4. Kotani Pay detects the cGHS release, burns cGHS, and sends equivalent GHS to recipient's MoMo number
5. Recipient receives MoMo credit alert on their phone
6. Payout receipt is written to Celo chain
7. All group members receive notification of successful payout
8. App dashboard updates to show payout has been made and who is next
9. Payout order advances to next member
10. If this was the last member: cycle is marked complete and the next cycle restarts automatically

---

## 9. Smart Contract Architecture — Celo Blockchain

### Why Celo

- Celo is a mobile-first blockchain built specifically for emerging markets and Africa
- cGHS (Ghana Cedi stablecoin on Celo) is pegged 1:1 to GHS — no currency conversion needed
- Celo supports phone-number-based wallet addresses natively
- Very low transaction fees (fractions of a cent per transaction)
- EVM-compatible — smart contracts are written in Solidity
- Native integration with Kotani Pay for MoMo on/off ramp in Ghana

### Contract Architecture

There are two smart contracts:

**Contract 1: GroupFactory**
- Deployed once by the eSusu platform
- Responsible for creating (deploying) a new SusuGroup contract every time a group is created on the platform
- Keeps a registry of all deployed group contracts
- Only the eSusu backend can call the factory to create new groups

**Contract 2: SusuGroup**
- One contract deployed per circle/group
- Stores: member wallet addresses, payout order array, contribution amount, contribution deadline, round number, cycle status
- Stores: contribution records (who paid, when, how much)
- Stores: emergency fund balances, guarantor debts, defaulter debts, and held payouts
- Holds all cGHS in escrow until payout conditions are met
- Contains all business logic: contribution validation, payout release, defaulter detection, penalty application
- Emits events: ContributionReceived, PayoutReleased, DefaulterFlagged, DefaulterCleared, PayoutHeld, HeldPayoutReleased, CycleComplete, CycleRestarted
- Can only be interacted with by verified member wallets and the eSusu backend

### Backend Interaction with Celo

- The eSusu backend (FastAPI) connects to the Celo network via Forno (Celo's free public RPC) or Quicknode (premium, for production)
- When a group is created on the app, the backend calls GroupFactory to deploy a new SusuGroup contract
- When a contribution payment is confirmed and cGHS is available in the member's wallet, the member wallet approves the SusuGroup contract and calls `contribute()` on-chain. The backend watches the emitted events and updates the database.
- The backend runs an event listener that watches all deployed SusuGroup contracts for emitted events
- When a PayoutReleased event is detected, the backend triggers the Kotani Pay off-ramp to send GHS to the recipient's MoMo

### Smart Contract Logic — Detailed Rules

**Contribution Rules:**
- Each member must send exactly the agreed contribution amount in cGHS
- Contributions become due after the configured round duration.
- Members have 24 hours after the due time to pay.
- After the 24-hour window, members get an additional 12-hour grace period.
- After the grace period: unpaid members are flagged as defaulters for that round.
- A returning defaulter must pay the current contribution plus a 10% late penalty before their defaulter flag is cleared. The penalty goes into the group emergency fund.

**Payout Rules:**
- Payout is only released when: all members have contributed OR grace period has passed and penalties applied
- Payout goes to the next wallet address in the payout order array
- Before releasing payout to a recipient: check if they have any outstanding guarantor debt — deduct up to 30% of payout amount and route it to the emergency fund contract
- After payout, payout order index advances by one

**Defaulter Rules:**
- If a member misses a contribution after the grace period: flag them as a defaulter on-chain
- Emit a DefaulterFlagged event — backend uses this to notify the guarantor and decrement trust scores
- No collateral to slash — instead, the debt is recorded against the guarantor on-chain
- When the guarantor's payout turn arrives: deduct up to 30% of their payout to cover the debt and send that amount to the emergency fund
- If debt is larger than 30% of one payout: carry the remainder forward and deduct again on the guarantor's next payout turn in subsequent cycles
- The defaulter's own payout is held while their missed-contribution debt remains unresolved.
- If the guarantor settles the defaulter's debt through payout deductions, the held defaulter payout is released to that guarantor.

**Emergency Fund Rules:**
- A separate balance is tracked inside the SusuGroup contract for the emergency fund
- Seeded at cycle start from each member's initial emergency fund contribution
- Receives deducted guarantor debt repayments automatically
- Emergency fund withdrawal requests are initiated on-chain by the member and require a 2/3 on-chain vote from eligible members.
- Once 2/3 threshold is met on-chain: contract releases the requested cGHS to the requesting member's wallet
- The released amount is recorded as a debt against the requesting member — deducted from their payout when their turn comes

**Cycle Completion:**
- When every member in the payout order has had a payout turn once, the cycle is complete
- The contract emits a CycleComplete event
- The contract automatically restarts the next cycle and emits CycleRestarted
- Any remaining emergency fund balance carries over to the next cycle or is distributed equally if the group closes
- The group can close through the close-group approval flow

---

## 10. MoMo to Celo Bridge — cGHS Flow

### The Problem

eSusu users pay and receive in Ghana Cedis (GHS) via Mobile Money. The Celo blockchain operates in cGHS (a stablecoin). These two worlds need to be bridged with minimal fees and no value loss.

### The Solution: Kotani Pay

Kotani Pay is an African fintech infrastructure provider that does three things in one API:
1. **MoMo collection (pull payments)** — debits a user's MoMo wallet directly (supports MTN, Telecel, and AirtelTigo). No separate MoMo provider integrations needed.
2. **On-ramp** — converts collected GHS to cGHS on the Celo blockchain (1 GHS = 1 cGHS, no conversion fee)
3. **Off-ramp** — burns cGHS and sends equivalent GHS to any MoMo number

This means Kotani Pay is the **only external financial integration** the backend needs. MTN, Telecel, and AirtelTigo are handled internally by Kotani Pay.

**Key property of cGHS:** 1 cGHS is always exactly equal to 1 GHS. There is no exchange rate, no currency conversion, no value loss.

### Full Money Flow — Contribution (GHS → cGHS → Contract)

1. Member opens eSusu app and taps "Pay Contribution"
2. Backend calls **Kotani Pay collection API** with: member's MoMo number, MoMo provider, and contribution amount
3. Kotani Pay initiates the MoMo debit directly — member receives a USSD prompt or push notification on their phone and approves
4. Kotani Pay confirms the GHS debit, mints the equivalent cGHS on Celo (1 GHS = 1 cGHS)
5. Kotani Pay/on-ramp flow makes cGHS available to the member wallet.
6. Member wallet approves the SusuGroup contract to spend the contribution amount.
7. Member wallet calls `contribute()` on the SusuGroup contract.
8. Smart contract pulls cGHS into escrow and emits ContributionReceived.
9. eSusu backend detects ContributionReceived via Web3.py and updates the app.

### Full Money Flow — Payout (Contract → cGHS → GHS)

1. Smart contract validates that all payout conditions are met for this round
2. Smart contract releases the accumulated cGHS to the recipient's Celo wallet address
3. eSusu backend detects the PayoutReleased event from the contract via Web3.py event listener
4. Backend calls **Kotani Pay off-ramp API** with: recipient MoMo number, MoMo provider, amount in cGHS
5. Kotani Pay receives the cGHS and burns it
6. Kotani Pay sends the equivalent GHS to the recipient's MoMo number
7. Recipient receives an SMS/MoMo alert confirming GHS has been credited to their MoMo wallet
8. Kotani Pay sends a webhook to the eSusu backend confirming delivery
9. eSusu backend updates the payout record and group dashboard

### Fee Considerations

- Celo network gas fees: negligible (fractions of a cent per transaction)
- Kotani Pay collection + on-ramp fee: negotiate flat fee or percentage for volume pricing
- Kotani Pay off-ramp fee: negotiate flat fee or percentage for volume pricing
- **No separate MoMo provider fees** — Kotani Pay handles MoMo internally and their fee covers this
- **Important:** eSusu charges a transparent 1.5% transaction fee on each contribution debit. The smart contract receives only the clean contribution amount, and payouts are not charged a platform fee.

---

## 11. Tech Stack

### Frontend (Web App)

| Layer | Technology | Reason |
|---|---|---|
| Framework | Next.js (React) | SSR for performance, great for dashboards |
| Styling | Tailwind CSS | Fast, clean UI development |
| State Management | Zustand or React Query | Lightweight, works well with async data |
| Web3 Connection | Wagmi + Viem | Modern Celo/EVM wallet connection |
| Wallet | RainbowKit or Celo's ContractKit | User-friendly wallet connection UI |

### Backend

| Layer | Technology | Reason |
|---|---|---|
| Framework | FastAPI (Python) | Fast, async-friendly, matches developer's Python background |
| Database | PostgreSQL | Reliable relational DB for financial data |
| ORM | SQLAlchemy 2.0 async | Clean async database interaction in Python |
| Migrations | Supabase CLI | Native migration tool for Supabase — versioned SQL files, no extra tooling needed |
| Task Queue | Celery + Redis | Handles scheduled contribution reminders and async jobs |
| Authentication | JWT tokens + bcrypt for passwords | Industry standard |
| Web3 / Blockchain | Web3.py | Python-native Ethereum/Celo interaction — connects to Celo RPC, deploys contracts, listens for events, and triggers on-chain calls from the FastAPI backend |

### Blockchain

| Layer | Technology | Reason |
|---|---|---|
| Blockchain | Celo | Mobile-first, cGHS stablecoin, low fees, Africa-focused |
| Smart Contracts | Solidity | EVM-compatible, large community, well-documented |
| Development Framework | Hardhat | Smart contract development, testing, deployment |
| RPC Node | Forno (dev) / Quicknode (prod) | Celo network access |
| MoMo Bridge | Kotani Pay API | Ghana MoMo ↔ Celo cGHS on/off ramp |

### Infrastructure

| Layer | Technology | Reason |
|---|---|---|
| Hosting | Railway, Render, or AWS | Reliable hosting for FastAPI backend |
| Database Hosting | Supabase or AWS RDS | Managed PostgreSQL |
| File Storage | Cloudinary or AWS S3 | KYC document storage (encrypted) |
| KYC Provider | Smile Identity or Smile ID | Ghana Card verification + face match for Africa |
| Push Notifications | Firebase Cloud Messaging | In-app push notifications |
| WhatsApp | WhatsApp Business API (via Twilio or 360dialog) | Notifications and reminders |
| Telegram | Telegram Bot API | Notifications and reminders |
| MoMo + Blockchain Bridge | Kotani Pay API | Single API that handles MoMo collection (MTN, Telecel, AirtelTigo), cGHS minting on Celo, and cGHS off-ramp back to MoMo. No separate MoMo provider integrations needed. |

---

## 12. Database Schema

All data is stored in PostgreSQL. Below is the full schema description.

### Table: users

| Column | Type | Description |
|---|---|---|
| id | UUID (PK) | Unique user identifier |
| phone_number | VARCHAR (UNIQUE) | User's phone number (used for login and MoMo) |
| full_name | VARCHAR | User's full legal name |
| password_hash | VARCHAR | Bcrypt hashed password |
| transaction_pin_hash | VARCHAR | Bcrypt hashed 4-digit PIN |
| kyc_status | ENUM | one of: pending, approved, rejected |
| ghana_card_number | VARCHAR | National ID number (encrypted at rest) |
| kyc_document_url | VARCHAR | Encrypted URL to stored Ghana Card image |
| selfie_url | VARCHAR | Encrypted URL to stored selfie image |
| celo_wallet_address | VARCHAR | User's Celo wallet address |
| momo_number | VARCHAR | User's linked MoMo number |
| momo_provider | ENUM | one of: mtn, telecel, airtel_tigo |
| trust_score | INTEGER | Current reputation score (default: 50, range: 0–100) |
| is_active | BOOLEAN | Account active status |
| created_at | TIMESTAMP | Account creation time |
| updated_at | TIMESTAMP | Last update time |

### Table: groups

| Column | Type | Description |
|---|---|---|
| id | UUID (PK) | Unique group identifier |
| name | VARCHAR | Group name |
| description | TEXT | Group description |
| photo_url | VARCHAR | Optional group photo |
| admin_id | UUID (FK → users) | Creator of the group |
| contribution_amount | DECIMAL | Amount each member contributes per round (GHS) |
| frequency | ENUM | one of: daily, weekly, monthly |
| max_members | INTEGER | Maximum number of members in this cycle |
| max_invite_depth | INTEGER | Maximum invite chain depth — locked at 3 |
| emergency_fund_seed | DECIMAL | Amount each member contributes to emergency fund at cycle start |
| emergency_fund_balance | DECIMAL | Current emergency fund balance (GHS) |
| emergency_fund_categories | TEXT[] | List of allowed emergency request categories set by admin |
| emergency_approval_threshold | DECIMAL | Fraction of members needed to approve emergency request — default 0.67 (2/3) |
| status | ENUM | one of: forming, active, paused, completed, closed |
| current_round | INTEGER | Current round number (starts at 1) |
| payout_order_type | VARCHAR | join_order / trust_score |
| smart_contract_address | VARCHAR | Deployed SusuGroup contract address on Celo |
| invite_link_token | VARCHAR (UNIQUE) | Unique token for invite link |
| cycle_start_date | TIMESTAMP | When the cycle officially started |
| created_at | TIMESTAMP | Group creation time |
| updated_at | TIMESTAMP | Last update time |

### Table: group_members

| Column | Type | Description |
|---|---|---|
| id | UUID (PK) | Unique membership record |
| group_id | UUID (FK → groups) | The group |
| user_id | UUID (FK → users) | The member |
| payout_position | INTEGER | Position in payout order (1 = first to receive) |
| invited_by | UUID (FK → users) | Who invited this member — this person is the guarantor |
| invite_level | INTEGER | Depth in invite tree (1 = direct admin invite, 2, or 3) |
| join_date | TIMESTAMP | When they joined the group |
| guarantor_debt | DECIMAL | Outstanding debt this member owes as guarantor for their invitee's default |
| emergency_advance | DECIMAL | Amount this member has taken from emergency fund — deducted from their payout |
| status | ENUM | one of: active, defaulted, removed, completed |
| has_received_payout | BOOLEAN | Whether they have received their payout this cycle |
| payout_received_at | TIMESTAMP | When they received their payout |

### Table: contributions

| Column | Type | Description |
|---|---|---|
| id | UUID (PK) | Unique contribution record |
| group_id | UUID (FK → groups) | The group |
| member_id | UUID (FK → users) | The contributing member |
| round_number | INTEGER | Which round this contribution is for |
| amount | DECIMAL | Contribution amount in GHS |
| amount_cghs | DECIMAL | Equivalent cGHS sent to contract |
| momo_transaction_id | VARCHAR | MoMo provider transaction reference |
| celo_tx_hash | VARCHAR | Celo blockchain transaction hash |
| status | ENUM | one of: pending, confirmed, failed, late |
| due_date | TIMESTAMP | When this contribution was due |
| paid_at | TIMESTAMP | When payment was confirmed |
| created_at | TIMESTAMP | Record creation time |

### Table: payouts

| Column | Type | Description |
|---|---|---|
| id | UUID (PK) | Unique payout record |
| group_id | UUID (FK → groups) | The group |
| recipient_id | UUID (FK → users) | Member receiving the payout |
| round_number | INTEGER | Which round this payout is for |
| amount | DECIMAL | Total payout amount in GHS |
| amount_cghs | DECIMAL | Amount in cGHS released by contract |
| celo_tx_hash | VARCHAR | Celo transaction hash for contract release |
| momo_transaction_id | VARCHAR | MoMo transaction reference for GHS credit |
| kotani_reference | VARCHAR | Kotani Pay off-ramp reference |
| status | ENUM | one of: pending, processing, completed, failed |
| released_at | TIMESTAMP | When contract released the cGHS |
| delivered_at | TIMESTAMP | When recipient received GHS on MoMo |

### Table: emergency_fund_requests

| Column | Type | Description |
|---|---|---|
| id | UUID (PK) | Unique request record |
| group_id | UUID (FK → groups) | The group |
| requester_id | UUID (FK → users) | Member requesting the withdrawal |
| amount | DECIMAL | Amount requested in GHS |
| category | VARCHAR | Must match one of the group's allowed categories |
| reason | TEXT | Member's explanation for the request |
| status | ENUM | one of: pending, approved, rejected, disbursed |
| votes_required | INTEGER | Number of approvals needed (2/3 of active members, rounded up) |
| votes_received | INTEGER | Current approval count |
| celo_tx_hash | VARCHAR | On-chain transaction hash when disbursed |
| created_at | TIMESTAMP | When request was submitted |
| resolved_at | TIMESTAMP | When request was approved, rejected, or disbursed |

### Table: emergency_fund_votes

| Column | Type | Description |
|---|---|---|
| id | UUID (PK) | Unique vote record |
| request_id | UUID (FK → emergency_fund_requests) | The request being voted on |
| voter_id | UUID (FK → users) | Member casting the vote |
| vote | ENUM | one of: approve, reject |
| voted_at | TIMESTAMP | When the vote was cast |
| UNIQUE | | (request_id, voter_id) — one vote per member per request |

### Table: guarantor_debts

| Column | Type | Description |
|---|---|---|
| id | UUID (PK) | Unique debt record |
| group_id | UUID (FK → groups) | The group |
| guarantor_id | UUID (FK → users) | The guarantor who owes the debt |
| defaulter_id | UUID (FK → users) | The member who defaulted |
| original_amount | DECIMAL | Total debt amount in GHS |
| remaining_amount | DECIMAL | Amount still outstanding |
| amount_recovered | DECIMAL | Amount already deducted from guarantor payouts |
| status | ENUM | one of: outstanding, partially_recovered, fully_recovered |
| created_at | TIMESTAMP | When the debt was created (defaulter flagged) |
| updated_at | TIMESTAMP | Last update time |

### Table: position_swaps

| Column | Type | Description |
|---|---|---|
| id | UUID (PK) | Unique swap record |
| group_id | UUID (FK → groups) | The group |
| requester_id | UUID (FK → users) | Member requesting the swap |
| target_id | UUID (FK → users) | Member being asked to swap |
| requester_position | INTEGER | Requester's current position |
| target_position | INTEGER | Target's current position |
| status | ENUM | one of: pending, accepted, declined, cancelled |
| requested_at | TIMESTAMP | When swap was requested |
| resolved_at | TIMESTAMP | When swap was accepted or declined |

### Table: disputes

| Column | Type | Description |
|---|---|---|
| id | UUID (PK) | Unique dispute record |
| group_id | UUID (FK → groups) | The group |
| raised_by | UUID (FK → users) | Member who raised the dispute |
| against_user | UUID (FK → users) | Member the dispute is against |
| dispute_type | ENUM | one of: missed_payment, incorrect_payout, fraud, other |
| description | TEXT | Detailed description of the dispute |
| evidence_url | VARCHAR | Optional link to evidence (screenshot, etc.) |
| status | ENUM | one of: open, under_review, resolved, escalated |
| resolution | TEXT | How the dispute was resolved |
| created_at | TIMESTAMP | When dispute was raised |
| resolved_at | TIMESTAMP | When dispute was closed |

### Table: notifications

| Column | Type | Description |
|---|---|---|
| id | UUID (PK) | Unique notification record |
| user_id | UUID (FK → users) | Recipient of notification |
| type | ENUM | one of: contribution_due, payment_confirmed, payout_released, missed_payment, swap_request, group_invite, cycle_complete, dispute_raised |
| title | VARCHAR | Short notification title |
| message | TEXT | Full notification message |
| channel | ENUM | one of: in_app, whatsapp, telegram |
| is_read | BOOLEAN | Whether user has seen this notification |
| sent_at | TIMESTAMP | When notification was sent |
| metadata | JSONB | Optional extra data (group_id, round_number, etc.) |

### Table: reputation_events

| Column | Type | Description |
|---|---|---|
| id | UUID (PK) | Unique event record |
| user_id | UUID (FK → users) | User whose score changed |
| event_type | ENUM | one of: on_time_payment, late_payment, missed_payment, cycle_completed, default, successful_invite |
| score_change | INTEGER | Positive or negative score delta |
| description | VARCHAR | Human-readable reason |
| group_id | UUID (FK → groups) | The group where this happened |
| created_at | TIMESTAMP | When this event occurred |

---

## 13. API Endpoints

All endpoints are REST, JSON-based, and require JWT authentication unless marked as public.

### Authentication

| Method | Endpoint | Description |
|---|---|---|
| POST | /auth/register | Register new user with phone, name, password |
| POST | /auth/verify-otp | Verify OTP sent to phone |
| POST | /auth/login | Login with phone and PIN |
| POST | /auth/refresh-token | Refresh JWT access token |
| POST | /auth/reset-pin | Initiate PIN reset via OTP |
| POST | /auth/kyc/upload | Upload Ghana Card and selfie for KYC |
| GET | /auth/kyc/status | Check KYC verification status |

### Users

| Method | Endpoint | Description |
|---|---|---|
| GET | /users/me | Get current user profile |
| PUT | /users/me | Update profile (name, photo) |
| GET | /users/me/trust-score | Get user trust score and history |
| POST | /users/link-momo | Link or update MoMo account |
| GET | /users/:id/public-profile | Get another user's public profile (trust score, KYC badge) |

### Groups

| Method | Endpoint | Description |
|---|---|---|
| POST | /groups | Create a new group |
| GET | /groups | List all groups current user belongs to |
| GET | /groups/:id | Get full group details |
| PUT | /groups/:id | Update group settings (only before cycle starts) |
| DELETE | /groups/:id | Close/delete a group (admin only) |
| POST | /groups/:id/start | Start the cycle (admin only, all members must have joined) |
| GET | /groups/:id/members | List all members with payout positions and status |
| GET | /groups/:id/progress | Get visual cycle progress data |

### Invitations

| Method | Endpoint | Description |
|---|---|---|
| POST | /groups/:id/invite | Generate or resend invite link |
| GET | /invites/:token | Get group details from invite token (public) |
| POST | /invites/:token/accept | Accept group invitation |
| POST | /invites/:token/decline | Decline group invitation |

### Contributions

| Method | Endpoint | Description |
|---|---|---|
| POST | /groups/:id/contribute | Initiate a contribution payment (triggers MoMo debit) |
| GET | /groups/:id/contributions | List all contributions for a group |
| GET | /groups/:id/contributions/round/:round | Get contributions for a specific round |
| GET | /users/me/contributions | Get all contributions made by current user |

### Payouts

| Method | Endpoint | Description |
|---|---|---|
| GET | /groups/:id/payouts | List all payouts made in a group |
| GET | /groups/:id/payouts/next | Get details of next upcoming payout |
| GET | /users/me/payouts | Get all payouts received by current user |

### Position Swaps

| Method | Endpoint | Description |
|---|---|---|
| POST | /groups/:id/swaps | Request a position swap with another member |
| GET | /groups/:id/swaps | List all swap requests in a group |
| PUT | /swaps/:id/accept | Accept a swap request |
| PUT | /swaps/:id/decline | Decline a swap request |

### Disputes

| Method | Endpoint | Description |
|---|---|---|
| POST | /groups/:id/disputes | Raise a dispute |
| GET | /groups/:id/disputes | List all disputes in a group |
| GET | /disputes/:id | Get dispute details |
| PUT | /disputes/:id/resolve | Resolve a dispute (admin or platform) |

### Notifications

| Method | Endpoint | Description |
|---|---|---|
| GET | /notifications | List all notifications for current user |
| PUT | /notifications/:id/read | Mark notification as read |
| PUT | /notifications/read-all | Mark all notifications as read |
| PUT | /users/me/notification-settings | Update notification channel preferences |

### Webhooks (Internal — used by Kotani Pay and MoMo providers)

| Method | Endpoint | Description |
|---|---|---|
| POST | /webhooks/momo/payment-confirmed | Called by MoMo provider when debit succeeds |
| POST | /webhooks/kotani/onramp-complete | Called by Kotani Pay when cGHS is minted and sent |
| POST | /webhooks/kotani/offramp-complete | Called by Kotani Pay when GHS is sent to recipient MoMo |

---

## 14. Notification Layer — WhatsApp and Telegram

### Design Principle

WhatsApp and Telegram are **companion channels only**, not the primary interface. All complex interactions (creating groups, managing settings, viewing dashboards) happen on the web app. WhatsApp and Telegram handle:
- Reminders
- Alerts
- Confirmations
- Quick action links (deep links back to web app)

### Linking Process

1. User creates account on web app
2. User goes to Settings → Notifications
3. User selects WhatsApp and/or Telegram
4. For WhatsApp: user scans a QR code or sends a linking code to the eSusu WhatsApp Business number
5. For Telegram: user taps a deep link that opens the eSusu Telegram bot and taps "Start"
6. Phone number is matched to their account — linking confirmed

### Notification Messages

**Contribution Due (sent 72h, 24h, 2h before due date):**
> "Hi [Name], your ₵[amount] contribution to [Group Name] is due in [time]. Tap here to pay: [deep link]"

**Payment Confirmed:**
> "✅ Payment confirmed! Your ₵[amount] contribution to [Group Name] for Round [X] has been received."

**Payout Released:**
> "🎉 [Name] has received their payout of ₵[amount] from [Group Name]. Next payout: [next member name]."

**Missed Payment Alert:**
> "⚠️ [Name] missed their contribution to [Group Name] for Round [X]. Grace period ends [date/time]."

**Swap Request:**
> "[Member Name] wants to swap payout positions with you in [Group Name]. You'd move from position [X] to position [Y]. Tap to review: [deep link]"

**Group Invite:**
> "[Admin Name] has invited you to join a susu circle: [Group Name]. ₵[amount]/[frequency]. Tap to view and accept: [deep link]"

**Cycle Complete:**
> "🏆 [Group Name] cycle complete! All members have received their payouts. Group can now restart or close."

### WhatsApp Menu (for users who prefer chat-based interaction)

Users can send the following commands to the WhatsApp Business number:

- **"1"** → View my groups and next due date
- **"2"** → Pay my contribution (returns a deep link)
- **"3"** → Check my payout position
- **"4"** → View my trust score
- **"5"** → Contact support

---

## 15. Dispute Resolution System

### Dispute Types

| Type | Description |
|---|---|
| missed_payment | A member claims another member has not paid when records show they should have |
| incorrect_payout | A member claims they received the wrong amount |
| fraud | A member claims fraudulent activity by another member or by the platform |
| other | Any other issue not covered above |

### Resolution Process

**Level 1 — Group Admin (0–72 hours)**
1. Dispute is raised by a member
2. Group admin is notified immediately
3. Admin reviews contribution and payout records on dashboard
4. Admin proposes a resolution
5. Both parties must acknowledge the resolution
6. If resolved: dispute is closed and outcome is recorded

**Level 2 — Platform Arbitration (72+ hours)**
1. If admin cannot resolve or the dispute involves the admin
2. Dispute is automatically escalated to eSusu platform arbitration team
3. Platform reviews on-chain records, MoMo transaction logs, and Kotani Pay records
4. Platform issues a binding decision within 72 hours of escalation
5. Outcome is recorded on-chain if it involves fund movements

**Possible Outcomes**
- Contribution reversal (if payment was debited but not recorded)
- Penalty applied to defaulting member
- Member removal from group
- Trust score adjustment for both parties
- Group dissolution in extreme cases

---

## 16. Reputation and Trust Score System

### Score Range

- Minimum: 0
- Default (new user): 50
- Maximum: 100

### Score Events and Impact

| Event | Score Change |
|---|---|
| On-time contribution | +2 |
| Late contribution (within grace period) | +0 (no change) |
| Missed contribution (after grace period) | -5 |
| Full cycle completed successfully | +10 |
| Invited a member who completed a full cycle | +5 |
| Dispute raised against you (confirmed) | -8 |
| Defaulter penalty paid | -2 |
| Account flagged for fraud | -50 |

### Score Usage

- Score is displayed on user profile as a visual badge (e.g. Bronze / Silver / Gold / Verified)
- Groups can set a minimum trust score requirement for joining
- Payout order in reputation-based groups is sorted highest score first
- Platform may allow high-trust users into larger groups or earlier payout positions

---

## 17. KYC and Identity Verification

### Provider

Use **Smile Identity** (also known as Smile ID) — Africa's leading KYC provider. They support Ghana Card verification and face match specifically for Ghanaian users.

### KYC Steps in Detail

1. **Document Upload:** User photographs front and back of their Ghana Card using their phone camera or file upload
2. **Document Extraction:** Smile ID extracts the name, ID number, date of birth, and photo from the card
3. **Database Verification:** Smile ID checks the extracted details against the Ghana National Identification Authority (NIA) database to confirm the card is genuine
4. **Face Match:** User takes a real-time selfie which is compared against the photo on the Ghana Card using biometric matching
5. **Result:** KYC is approved or rejected. Rejection reasons are provided so the user can retry.

### Data Storage Rules

- Ghana Card images and selfies are stored encrypted at rest in cloud storage (AWS S3 or Cloudinary with encryption enabled)
- Only the KYC verification status and Ghana Card number (encrypted) are stored in the database
- Raw document images are never returned in API responses
- Compliance with Ghana's Data Protection Act 2012 is required

---

## 18. Revenue Model

eSusu charges a transparent platform fee. The fee is not hidden — it is shown to users before they join a group.

### Primary Revenue: Contribution Transaction Fee

- Charge **1.5% of each contribution payment** as a transaction fee
- Fee is collected at the MoMo debit stage through Kotani Pay before cGHS reaches the smart contract
- The smart contract receives only the clean contribution amount and releases payouts without a platform fee
- Example: If a contribution is ₵100, the member is debited ₵101.50, ₵1.50 goes to the platform wallet, and ₵100 enters the group contract
- This fee covers: Kotani Pay costs, Celo gas fees, infrastructure costs, and profit margin

### Secondary Revenue: Premium Group Features (Phase 2)

- Larger group sizes (above a free tier limit)
- Advanced analytics for group admins
- Priority dispute resolution
- Custom group branding

### Future Revenue: Micro-Loans (Phase 3, requires licensing)

- Members with high trust scores can apply for micro-loans against their contribution history
- Loan interest is shared between the platform and a licensed partner bank
- Requires Bank of Ghana fintech lending license or partnership with a licensed savings and loans company

---

## 19. Regulatory Considerations

### Bank of Ghana (BoG) Regulations

- eSusu must not hold customer funds directly without a BoG license
- By using Celo smart contracts and Kotani Pay as the regulated intermediary, eSusu acts as a **technology platform** not a financial institution
- However, legal advice from a Ghana-based fintech lawyer is strongly recommended before launch
- Register the company as a technology company in Ghana (Ghana Registration Service)

### Data Protection

- Comply with Ghana's Data Protection Act 2012
- Register with the Data Protection Commission (DPC) before collecting user data
- Implement a clear privacy policy
- Users must explicitly consent to data collection and KYC processing

### AML and KYC Compliance

- KYC via Smile Identity satisfies basic Anti-Money Laundering (AML) requirements
- Set transaction limits appropriate for informal savings (e.g. max ₵10,000 per payout per cycle) to stay below BoG reporting thresholds
- Implement transaction monitoring for suspicious patterns

### Celo and Crypto Regulations in Ghana

- As of 2025, the Bank of Ghana has not banned crypto but has issued caution notices
- cGHS is a stablecoin representing GHS value — it is not speculative crypto
- Position eSusu as a "mobile-money-powered savings platform" in all public communications
- Avoid using the word "crypto" or "blockchain" in user-facing marketing — focus on the user benefit: "safe, transparent group savings"

---

## 20. Platform Targets

### Primary Platform: Web App

- The web app is the core interface
- All dashboards, group management, contribution history, payout tracking, and dispute management happen here
- Fully responsive — must work well on mobile browsers (most users will be on phones)
- Progressive Web App (PWA) support recommended so users can install it on their home screen without going through an app store

### Companion Channel: WhatsApp

- Notifications and reminders only
- Deep links back to web app for all actions
- WhatsApp menu for quick status checks
- Requires WhatsApp Business API access (apply through Meta or use a provider like Twilio or 360dialog)

### Companion Channel: Telegram

- Same as WhatsApp in functionality
- Telegram Bot API is free and easier to set up than WhatsApp Business API
- Good for tech-savvy users and diaspora communities

### Future: Native Mobile App (Phase 3)

- React Native app for iOS and Android
- Uses the same backend APIs
- Adds biometric authentication (Face ID, fingerprint)
- Adds push notifications natively

---

## 21. Build Phases and Roadmap

### Phase 1 — MVP (Target: 3–4 months)

**Goal:** Prove the core concept works with a small group of real users in Ghana.

**What to build:**
- User registration, OTP, login
- KYC with Smile Identity (Ghana Card + selfie)
- Group creation with basic settings (amount, frequency, member count)
- Invite-only member joining
- MoMo contribution collection (MTN first, then others)
- Kotani Pay on-ramp: GHS → cGHS → Celo contract
- SusuGroup smart contract: contribution recording, escrow, payout release
- Kotani Pay off-ramp: cGHS → GHS → MoMo
- WhatsApp notifications (reminders and confirmations)
- Basic dashboard showing group progress, who paid, who is next
- Join-order payout system (admin last)

**What to defer:**
- Telegram integration
- Mutual position swaps
- Reputation system
- Dispute resolution panel
- Collateral system
- Micro-loans

**Success metric for Phase 1:** 10 real groups complete at least one full cycle successfully.

---

### Phase 2 — Growth (Target: 3–4 months after Phase 1)

**What to add:**
- Telegram integration
- Full reputation and trust score system
- Mutual position swap system
- Collateral deposit and management
- Dispute resolution system (admin + escalation)
- Community vouching (guarantor system)
- Telecel and AirtelTigo MoMo support
- Premium group features
- Group invite management (resend, cancel, expire)
- Admin controls (pause, remove member, end cycle)

**Success metric for Phase 2:** 100 active groups, trust score system showing measurable impact on default rates.

---

### Phase 3 — Scale (Target: 6+ months after Phase 2)

**What to add:**
- Native iOS and Android mobile apps (React Native)
- Micro-loan product (requires BoG licensing or partnership)
- Cross-border diaspora groups (GHS ↔ other African currencies via Celo)
- Public API for third-party integrations
- Agent network (give existing susu collectors a digital tool to manage their groups)
- Expand to Nigeria (Ajo/Esusu), Kenya (Chama), South Africa (Stokvel) with local branding

---

## 22. Key Decisions and Reasoning

This section documents the important decisions made during planning and why they were made. This is critical context for any developer or AI agent continuing work on this project.

| Decision | What was decided | Why |
|---|---|---|
| Blockchain | Celo instead of Polygon | cGHS stablecoin eliminates currency conversion and fees. Celo is mobile-first and Africa-focused. Kotani Pay has native Celo + Ghana MoMo integration. |
| Stablecoin | cGHS (Celo Ghana Cedi) | 1:1 with GHS. No exchange rate risk. No conversion fees. Users receive exactly what they contribute. |
| MoMo Bridge | Kotani Pay | Best option for Ghana MoMo ↔ Celo. Supports MTN, Telecel, AirtelTigo. African-built. |
| Fund Custody | Smart contract escrow (no human holds funds) | Solves the core trust problem. No one — including the platform owner — can steal or redirect funds. |
| Collateral | No upfront collateral required | Replaced entirely by the guarantor liability system. Requiring collateral is a barrier to entry and doesn't reflect how trust actually works in Ghanaian susu culture. |
| Guarantor Liability | Inviter is liable for their direct invitee only | Each person is responsible for exactly one hop — the person they invited. Approving does not create liability. Admin is liable for Level 1 only. Clean, simple, culturally familiar. |
| Debt Recovery | Deducted from guarantor's payout (max 30% per round) | Avoids asking people to pay out of pocket. Debt is recovered automatically and gradually without destroying the guarantor's relationship with the platform. |
| Emergency Fund | Seeded at cycle start + grows from debt recovery | Solves the "need money before my turn" problem. Fund is owned by the group, not the platform. |
| Emergency Approval | 2/3 majority vote, not unanimous | Unanimous approval creates a bottleneck — one unresponsive member can block an urgent request. 2/3 is fair and fast enough for genuine emergencies. |
| Invite Depth Cap | Maximum 3 levels deep | Beyond 3 levels, admin approval becomes meaningless — the admin doesn't personally know the person at all. Capping at 3 keeps the trust chain meaningful. |
| Payout Order | Join order by default, admin last | Simple, transparent, fair. Admin going last signals commitment and builds member trust. |
| Position Changes | Mutual consent swap only (no bidding) | Prevents wealthy members from buying early positions. Preserves fairness and community feel. |
| Group Access | Invite-only | Social trust is the foundation. Public groups would invite fraud. The digital platform amplifies existing trust, not replaces it. |
| MVP Stack | FastAPI (Python) + Next.js + PostgreSQL (Supabase) | Matches the developer's Python background. Fast to build, easy to maintain, well-documented. |
| Migrations | Supabase CLI (not Alembic) | Already using Supabase — native CLI migrations are simpler, track changes as versioned SQL files, and integrate directly with the Supabase dashboard. No benefit to running Alembic alongside. |
| MoMo Bridge | Kotani Pay only (no separate MoMo provider APIs) | Kotani Pay handles MoMo collection (pull payments), cGHS minting, and off-ramp in one API. Integrating MTN, Telecel, and AirtelTigo separately is unnecessary and adds complexity. Kotani Pay abstracts all three internally. |
| KYC Provider | Smile Identity | Only major KYC provider with native Ghana Card + NIA database verification. Already used by MTN Ghana and other fintechs. |
| Platform Fee | 1.5% of each contribution debit | Collected via Kotani Pay before cGHS reaches the contract. The contract receives clean contribution amounts and payouts have no platform fee. |
| WhatsApp/Telegram | Companion channels, not primary UI | Susu involves complex financial decisions. Users need to SEE data visually (who paid, balances, positions). Chat-only is insufficient for trust-heavy finance. |
| Regulation | Position as technology platform, not financial institution | Avoids need for BoG license in Phase 1. Kotani Pay holds the regulated money movement. eSusu is the logic and UX layer. |

visualized on the eSusu Miro board: https://miro.com/app/board/uXjVHdE9ldM=/*
