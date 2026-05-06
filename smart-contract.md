# eSusu Smart Contracts — Full Specification

> **Purpose:** This document describes the complete internal structure of both smart contracts used in the eSusu platform. No code is included. This document is written so that any Solidity developer or AI agent can read it and implement the contracts from scratch.
>
> **Blockchain:** Celo Mainnet
> **Language:** Solidity
> **Development Framework:** Hardhat
> **Token:** cGHS, cUSD, cNAIRA (cGHS - Celo Ghana Cedi stablecoin — 1 cGHS = 1 GHS at all times, cUSD - Celo Dollar stablecoin — 1 cUSD = 1 USD at all times, cNAIRA - Celo Nigeria Naira stablecoin — 1 cNAIRA = 1 NGN at all times)
> **Companion documents:** eSusu_Build_Guide.md, eSusu_Frontend_Guide.md

---

## Overview

There are exactly two smart contracts in the eSusu system:

| Contract | Deployed | Purpose |
|---|---|---|
| GroupFactory | Once, by the platform | Creates and tracks all SusuGroup contracts |
| SusuGroup | Once per group | Holds all funds, logic, and state for a single circle |

**Why two contracts?**
Each group's funds and logic are fully isolated in their own SusuGroup contract. A bug or exploit in one group cannot affect any other group. This is the standard factory pattern used in DeFi and fintech smart contract systems.

---

## Contract 1: GroupFactory

### Purpose
Deployed once by the eSusu platform owner. Acts as the entry point for creating new circles. Keeps a registry of all groups. The eSusu backend interacts with this contract to spin up a new SusuGroup every time a group is created in the app.

---

### State Variables

- **owner** — address of the eSusu platform wallet. Only this address can call restricted functions.
- **platformFeeWallet** — address where all 1% platform fees are sent after each payout.
- **platformFeePercent** — the fee percentage charged on each payout. Default: 1 (representing 1%).
- **groupContracts** — mapping of backend group ID (bytes32) to deployed SusuGroup contract address.
- **allGroups** — array of all deployed SusuGroup contract addresses. Used for enumeration.
- **totalGroupsCreated** — running counter of all groups ever created on the platform.

---

### Functions

**createGroup**
- Callable by: platform owner only
- Parameters: group ID (bytes32), contribution amount, frequency in seconds, max members, emergency fund seed amount, emergency fund categories (array of bytes32 hashes), emergency approval threshold, payout order type
- What it does: Deploys a new SusuGroup contract with the provided parameters. Stores the new contract address in the groupContracts mapping and appends it to allGroups. Increments totalGroupsCreated. Emits GroupCreated event.

**getGroupContract**
- Callable by: anyone
- Parameters: group ID (bytes32)
- What it does: Returns the SusuGroup contract address for a given backend group ID.

**getAllGroups**
- Callable by: anyone
- What it does: Returns the full array of all deployed SusuGroup addresses.

**updateFeeWallet**
- Callable by: platform owner only
- Parameters: new wallet address
- What it does: Updates the platformFeeWallet address. Emits FeeWalletUpdated event.

**updatePlatformFee**
- Callable by: platform owner only
- Parameters: new fee percentage (uint8, max 10)
- What it does: Updates the platformFeePercent. Emits PlatformFeeUpdated event.

**transferOwnership**
- Callable by: platform owner only
- Parameters: new owner address
- What it does: Transfers platform ownership to a new wallet address. Emits OwnershipTransferred event.

---

### Events

- **GroupCreated** — emits: group ID, SusuGroup contract address, timestamp
- **FeeWalletUpdated** — emits: old wallet, new wallet
- **PlatformFeeUpdated** — emits: old fee, new fee
- **OwnershipTransferred** — emits: old owner, new owner

---

---

## Contract 2: SusuGroup

### Purpose
One contract deployed per circle. Holds all cGHS contributions in escrow. Enforces all contribution, payout, defaulter, and emergency fund rules automatically with no human intervention. Communicates results back to the eSusu backend through events.

---

### State Variables

#### Group Configuration
Set once at deployment. Never changes after deployment.

- **groupId** — bytes32 reference to the backend database group ID
- **factory** — address of the GroupFactory that deployed this contract
- **platformFeeWallet** — address to send 1% fee on each payout
- **platformFeePercent** — fee percentage, default 1
- **contributionAmount** — amount in cGHS each member must pay per round
- **roundDuration** — duration of each round in seconds (daily = 86400, weekly = 604800, monthly = 2592000)
- **maxMembers** — total number of member slots in this group
- **maxInviteDepth** — hardcoded to 3. Members cannot be added at a depth deeper than this.
- **emergencyFundSeedAmount** — amount in cGHS each member contributes to emergency fund at cycle start
- **emergencyApprovalThreshold** — fraction of members required to approve an emergency request. Default: 67 (representing 67%, i.e. 2/3)
- **allowedEmergencyCategories** — array of bytes32 hashes representing the allowed emergency request categories set by admin at group creation
- **cghsToken** — address of the cGHS ERC20 token contract on Celo

#### Group State
Changes throughout the lifecycle of the group.

- **cycleStatus** — current status. One of: forming (0), active (1), paused (2), completed (3), closed (4)
- **currentRound** — current round number. Starts at 0, increments to 1 when cycle starts.
- **currentRoundDeadline** — UNIX timestamp of when the current round closes
- **payoutOrder** — ordered array of member wallet addresses. Index 0 = first to receive. Admin is always last.
- **payoutIndex** — current index in payoutOrder pointing to who receives the next payout
- **emergencyFundBalance** — current cGHS balance of the emergency fund held in this contract
- **roundTotalCollected** — running total of cGHS collected in the current round
- **activeMemberCount** — number of currently active (non-removed, non-defaulted) members. Used for vote threshold calculation.

#### Per-Member State (all stored as mappings from address)

- **isMember** — address → bool. Whether this address is a registered member.
- **isAdmin** — address → bool. Whether this address is the group admin.
- **invitedBy** — address → address. Records who invited each member (their guarantor).
- **inviteLevel** — address → uint8. Depth in invite tree (1, 2, or 3).
- **hasPaidThisRound** — address → bool. Whether member has paid for the current round. Resets to false at start of each new round.
- **hasReceivedPayout** — address → bool. Whether member has received their payout in the current cycle.
- **guarantorDebt** — address → uint256. Outstanding cGHS debt this member owes as a guarantor due to their invitee defaulting.
- **emergencyAdvance** — address → uint256. Amount of cGHS this member has taken from the emergency fund. Deducted from their payout when their turn comes.
- **isDefaulter** — address → bool. Whether this member has been flagged as a defaulter in the current cycle.
- **hasVotedOnRequest** — requestId → address → bool. Tracks whether a member has voted on a specific emergency request. Prevents double voting.

---

### Structs

**EmergencyRequest**
Represents a single emergency fund withdrawal request raised by a member.

- requestId — uint256 unique identifier
- requester — address of the member requesting funds
- amount — cGHS amount requested
- category — bytes32 hash of the category (must match an allowed category)
- status — uint8: pending (0), approved (1), rejected (2), disbursed (3)
- approvalVotes — uint256 count of approve votes received
- rejectionVotes — uint256 count of reject votes received
- createdAt — UNIX timestamp of when request was submitted
- resolvedAt — UNIX timestamp of when request was approved, rejected, or disbursed

**RoundRecord**
Stored on-chain as a historical record after each round closes.

- roundNumber — which round this was
- totalCollected — total cGHS collected from members in this round
- defaulters — array of addresses that did not pay
- guarantorDeductions — array of (guarantor address, amount deducted) pairs applied this round
- payoutRecipient — address of the member who received the payout
- grossPayoutAmount — payout before fee and deductions
- netPayoutAmount — payout after fee and guarantor debt deduction
- platformFeeCollected — amount sent to fee wallet
- completedAt — UNIX timestamp

---

### Modifiers

Access control guards applied to functions to restrict who can call them.

- **onlyPlatform** — reverts if caller is not the platform owner wallet. Applied to all administrative functions.
- **onlyMember** — reverts if caller's address is not registered as a member. Applied to contribution, voting, and emergency request functions.
- **onlyAdmin** — reverts if caller is not the group admin address. Currently not used for financial actions — kept for potential future admin-specific functions.
- **onlyWhenActive** — reverts if cycleStatus is not active. Prevents contributions or payouts when group is forming, paused, or completed.
- **onlyWhenForming** — reverts if cycleStatus is not forming. Applied to member addition and payout order setup functions.
- **notDefaulter** — reverts if the caller has been flagged as a defaulter. Prevents defaulters from taking certain actions until debt is resolved.
- **validAmount** — reverts if the cGHS amount sent does not exactly match the expected amount for that action.

---

### Functions

#### Setup Functions
Called during group formation (cycleStatus = forming). Before the cycle starts.

---

**addMember**
- Callable by: platform only
- Modifier: onlyPlatform, onlyWhenForming
- Parameters: member address, guarantor address, invite level (uint8)
- Validation:
  - invite level must be 1, 2, or 3. Revert if > 3.
  - member address must not already be registered
  - guarantor must already be a registered member (except for Level 1 where guarantor is admin)
  - group must not be full (current member count < maxMembers)
- What it does: Registers the member. Sets isMember to true. Records invitedBy and inviteLevel. Increments activeMemberCount. Emits MemberAdded event.

---

**setPayoutOrder**
- Callable by: platform only
- Modifier: onlyPlatform, onlyWhenForming
- Parameters: ordered array of member addresses
- Validation:
  - array length must equal maxMembers
  - all addresses in array must be registered members
  - no duplicates
  - admin address must be the last element in the array
- What it does: Sets the payoutOrder array. Sets payoutIndex to 0. Emits PayoutOrderSet event.

---

**startCycle**
- Callable by: platform only
- Modifier: onlyPlatform, onlyWhenForming
- Validation:
  - activeMemberCount must equal maxMembers (group must be full)
  - payoutOrder must already be set
- What it does:
  - Changes cycleStatus to active
  - Sets currentRound to 1
  - Sets currentRoundDeadline to now + roundDuration
  - Collects emergency fund seed: transfers emergencyFundSeedAmount from each member's wallet into this contract and adds to emergencyFundBalance. Note: members must have pre-approved this transfer via ERC20 approval before startCycle is called.
  - Emits CycleStarted event with cycle start timestamp and full payout order array.

---

#### Contribution Functions

---

**contribute**
- Callable by: members only
- Modifier: onlyMember, onlyWhenActive, validAmount
- Parameters: none (amount is inferred from contributionAmount state variable)
- Validation:
  - block.timestamp must be before currentRoundDeadline
  - hasPaidThisRound for caller must be false
  - caller must not be flagged as defaulter (isDefaulter = true) unless they are paying to clear their defaulter status — in this case allow contribution
- What it does:
  - Transfers exactly contributionAmount cGHS from caller's wallet to this contract via ERC20 transferFrom. Caller must have approved this amount beforehand.
  - Sets hasPaidThisRound for caller to true
  - Increments roundTotalCollected by contributionAmount
  - Emits ContributionReceived event
  - Calls checkRoundComplete to see if all members have paid

---

**checkRoundComplete**
- Internal function, called after each contribution
- What it does: Counts how many members have hasPaidThisRound = true. If count equals activeMemberCount (all active members have paid), calls closeRound immediately without waiting for the deadline.

---

**closeRound**
- Callable by: platform only (also called internally by checkRoundComplete)
- Modifier: onlyWhenActive
- Validation: block.timestamp must be >= currentRoundDeadline OR all members have paid
- What it does:
  - Identifies all members where hasPaidThisRound = false — these are defaulters
  - For each defaulter: sets isDefaulter to true. Looks up their guarantor via invitedBy mapping. Increments guarantorDebt for the guarantor by contributionAmount. Emits DefaulterFlagged event.
  - Stores a RoundRecord on-chain
  - Calls releasePayout
  - Resets hasPaidThisRound to false for all members
  - Increments currentRound
  - Sets new currentRoundDeadline to now + roundDuration
  - Emits RoundClosed event

---

#### Payout Functions

---

**releasePayout**
- Internal function, called by closeRound
- What it does:
  1. Identifies the recipient: payoutOrder[payoutIndex]
  2. Calculates gross payout: roundTotalCollected
  3. Calculates platform fee: grossPayout × platformFeePercent / 100
  4. Transfers platform fee to platformFeeWallet
  5. Net payout after fee = grossPayout - platformFee
  6. Checks if recipient has outstanding guarantorDebt > 0:
     - If yes: calculates maximum deduction = netPayout × 30 / 100
     - Deduction = minimum of (guarantorDebt, maximumDeduction)
     - Transfers deduction amount to emergencyFundBalance (adds to contract's emergency fund)
     - Decrements guarantorDebt by deduction amount
     - Emits GuarantorDeducted event
  7. Checks if recipient has outstanding emergencyAdvance > 0:
     - If yes: same 30% cap logic — deducts from net payout, reduces emergencyAdvance, returns funds to emergencyFundBalance
  8. Final payout = netPayout - guarantorDeduction - emergencyAdvanceDeduction
  9. Transfers final payout cGHS to recipient's wallet
  10. Sets hasReceivedPayout for recipient to true
  11. Increments payoutIndex
  12. Emits PayoutReleased event with gross amount, net amount, all deductions itemized
  13. Calls checkCycleComplete

---

**checkCycleComplete**
- Internal function, called after each payout
- What it does: Checks if payoutIndex equals payoutOrder.length (all members have received). If yes: sets cycleStatus to completed. Emits CycleComplete event with remaining emergencyFundBalance.

---

#### Emergency Fund Functions

---

**createEmergencyRequest**
- Callable by: members only
- Modifier: onlyMember, onlyWhenActive, notDefaulter
- Parameters: amount (uint256), category (bytes32)
- Validation:
  - category must exist in allowedEmergencyCategories array
  - amount must be > 0 and <= emergencyFundBalance
  - caller must not have another pending emergency request open
- What it does: Creates a new EmergencyRequest struct. Assigns it a unique request ID. Stores it. Emits EmergencyRequestCreated event.

---

**voteOnEmergencyRequest**
- Callable by: members only
- Modifier: onlyMember, onlyWhenActive
- Parameters: requestId (uint256), approve (bool)
- Validation:
  - request must exist and be in pending status
  - caller must not have already voted on this request (hasVotedOnRequest)
  - caller must not be the requester (cannot vote on your own request)
- What it does:
  - Records the vote. Sets hasVotedOnRequest for this requestId and caller to true.
  - If approve = true: increments approvalVotes
  - If approve = false: increments rejectionVotes
  - Emits EmergencyVoteCast event
  - Calculates required approvals: ceiling of (activeMemberCount × emergencyApprovalThreshold / 100)
  - If approvalVotes >= required: calls disburseEmergencyFund
  - Calculates maximum rejections allowed: activeMemberCount - required
  - If rejectionVotes > maximum rejections allowed: marks request as rejected. Emits EmergencyRequestRejected event.

---

**disburseEmergencyFund**
- Internal function, called when approval threshold is met
- Parameters: requestId
- What it does:
  - Marks request status as disbursed
  - Transfers requested cGHS amount to requester's wallet
  - Decrements emergencyFundBalance by the amount
  - Increments emergencyAdvance for the requester by the amount (they owe this back at payout time)
  - Records resolvedAt timestamp on the request
  - Emits EmergencyFundDisbursed event

---

#### Position Swap Functions

---

**executeSwap**
- Callable by: platform only
- Modifier: onlyPlatform, onlyWhenForming (swaps can only happen before cycle starts)
- Parameters: addressA (address), addressB (address)
- Validation:
  - Both addresses must be registered members
  - Neither address should have already received a payout (hasReceivedPayout = false for both)
  - cycleStatus must be forming — swaps are locked once cycle starts
- What it does:
  - Finds the index of addressA and addressB in the payoutOrder array
  - Swaps their positions in the array
  - Emits SwapExecuted event with both addresses and their new positions

---

#### Administrative Functions

---

**pauseCycle**
- Callable by: platform only
- Modifier: onlyPlatform, onlyWhenActive
- What it does: Sets cycleStatus to paused. No contributions or payouts can happen while paused. Emits CyclePaused event.

---

**resumeCycle**
- Callable by: platform only
- Modifier: onlyPlatform
- Validation: cycleStatus must be paused
- What it does: Sets cycleStatus back to active. Emits CycleResumed event.

---

**extendRoundDeadline**
- Callable by: platform only
- Modifier: onlyPlatform, onlyWhenActive
- Parameters: additionalSeconds (uint256)
- Validation: additionalSeconds must be > 0 and <= 7 days (604800 seconds). Cannot extend by more than 7 days at a time.
- What it does: Adds additionalSeconds to currentRoundDeadline. Used in exceptional circumstances (e.g. MoMo network downtime in Ghana). Emits RoundDeadlineExtended event.

---

**removeMember**
- Callable by: platform only
- Modifier: onlyPlatform, onlyWhenForming
- Parameters: member address
- Validation: cycleStatus must be forming. Cannot remove members after cycle has started.
- What it does: Sets isMember to false. Decrements activeMemberCount. Removes from payoutOrder if already set. Emits MemberRemoved event.

---

**closeGroup**
- Callable by: platform only
- Modifier: onlyPlatform
- Validation: cycleStatus must be completed or active (platform can force-close in exceptional cases)
- What it does:
  - Sets cycleStatus to closed
  - If emergencyFundBalance > 0: distributes remaining balance equally among all members who are not flagged defaulters. Transfers each share to their wallet.
  - Emits GroupClosed event with final emergency fund balance and distribution amounts.

---

### Full Events Reference

Every significant action emits an event. The eSusu FastAPI backend maintains an event listener using **Web3.py + asyncio** that watches all deployed SusuGroup contracts and reacts to these events to update the database, send notifications, and trigger off-ramp payouts via Kotani Pay.

| Event | Parameters emitted | Backend action triggered |
|---|---|---|
| MemberAdded | groupId, memberAddress, inviteLevel, guarantorAddress, timestamp | Update group_members table |
| PayoutOrderSet | groupId, payoutOrderArray, timestamp | Update payout positions in DB |
| CycleStarted | groupId, startTimestamp, payoutOrderArray | Mark cycle as active in DB, send start notifications |
| ContributionReceived | groupId, roundNumber, memberAddress, amount, timestamp | Mark contribution as confirmed in DB, send confirmation notification |
| RoundClosed | groupId, roundNumber, totalCollected, defaulterAddresses, timestamp | Update round status in DB |
| DefaulterFlagged | groupId, roundNumber, defaulterAddress, guarantorAddress, debtAmount | Update defaulter status, notify guarantor, decrement trust scores |
| GuarantorDeducted | groupId, guarantorAddress, defaulterAddress, amountDeducted, remainingDebt | Update guarantor_debts table |
| PayoutReleased | groupId, roundNumber, recipientAddress, grossAmount, platformFee, guarantorDeduction, emergencyDeduction, netAmount | Trigger Kotani Pay off-ramp, update payouts table, send payout notification to group |
| EmergencyRequestCreated | groupId, requestId, requesterAddress, amount, category, timestamp | Create emergency_fund_requests record, notify all members to vote |
| EmergencyVoteCast | groupId, requestId, voterAddress, vote, approvalCount, rejectionCount | Update emergency_fund_votes table, update vote counts |
| EmergencyRequestApproved | groupId, requestId, approvalCount | Update request status in DB |
| EmergencyRequestRejected | groupId, requestId | Update request status, notify requester |
| EmergencyFundDisbursed | groupId, requestId, recipientAddress, amount, newFundBalance | Update emergency_fund_requests status, notify group |
| SwapExecuted | groupId, addressA, newPositionA, addressB, newPositionB | Update payout positions in DB, notify both members |
| CyclePaused | groupId, timestamp | Update group status in DB, notify all members |
| CycleResumed | groupId, timestamp | Update group status in DB, notify all members |
| RoundDeadlineExtended | groupId, roundNumber, newDeadline | Update round deadline in DB, notify all members |
| MemberRemoved | groupId, memberAddress | Update group_members status in DB |
| CycleComplete | groupId, emergencyFundRemainingBalance | Mark cycle complete in DB, notify all members |
| GroupClosed | groupId, emergencyFundBalance, distributionPerMember | Mark group closed in DB, trigger Kotani Pay for fund distribution |

---

## Security Considerations

These are the key security rules that must be enforced in the implementation:

- **No reentrancy:** All functions that transfer cGHS must use the checks-effects-interactions pattern. Update all state variables before making any external token transfers.
- **ERC20 approval required:** Members must approve the SusuGroup contract to spend their cGHS before contributing or seeding the emergency fund. The backend handles this approval flow.
- **Integer overflow:** Use Solidity 0.8.x or higher — overflow checks are built in.
- **Only platform can trigger financial actions:** closeRound, releasePayout, and closeGroup are platform-only to prevent members from manipulating timing.
- **Immutable configuration:** All group configuration variables (contributionAmount, maxMembers, etc.) are set at deployment and cannot be changed. This prevents any manipulation of the rules mid-cycle.
- **Emergency fund cannot be drained:** disburseEmergencyFund validates that the requested amount does not exceed emergencyFundBalance before transferring. The contract cannot send more than it holds.
- **Admin cannot bypass rules:** The admin wallet has no special financial privileges inside the contract. The admin goes last in the payout order and contributes like everyone else.
