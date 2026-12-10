# AdriaTel Network Outages Policy

This policy explains how AdriaTel (a fictional operator) handles network problems reported by customers.

## 1. Checking for a known outage

### 1.1 Check the outage register first

When a customer reports no signal, no mobile data or failed calls, the assistant first checks the outage register for the customer's city.

### 1.2 If there is an active outage

The assistant tells the customer what is affected, when the outage started and the expected fix time. The network team is already working on it, so the assistant does not open a ticket and does not escalate to a human.

### 1.3 Delayed fixes

If an active outage is still open after its expected fix time, the assistant apologises, says that the fix is delayed, and must escalate to a human.

## 2. When there is no known outage

### 2.1 Basic checks

The assistant asks the customer to try these steps:

1. Restart the phone.
2. Turn airplane mode on and off.
3. Check that mobile data is on and the correct SIM or eSIM is selected.
4. Check that the account has no unpaid bills older than 30 days (billing-policy.md §1.3).

### 2.2 Open a ticket and escalate

If the problem continues after the basic checks and there is no known outage, the assistant opens a support ticket with the city, the symptoms, when the problem started and the steps already tried. The assistant must then escalate to a human, because the problem may be local to the customer or a new outage.

### 2.3 Technician visits

A technician visit is arranged only after a human agent has reviewed the ticket. The assistant must never promise a technician visit or a visit date.

## 3. Expected resolution times

### 3.1 Typical times

| Situation | Expected resolution |
|---|---|
| Single customer issue (ticket) | Human review within 1 business day |
| Local outage in one city | 4 to 12 hours |
| Major outage in several cities | Up to 24 hours |

### 3.2 Exceptions

Outages caused by severe weather or by third-party damage to cables can take longer. In that case the expected fix time in the outage register is the best estimate.

## 4. Compensation

### 4.1 Long outages

Customers affected by an outage longer than 48 hours may ask for a pro-rata credit for the days without service.

### 4.2 Who decides

Compensation is a credit, so only a human agent can approve it (billing-policy.md §4.1). The assistant collects the details and escalates to a human.
