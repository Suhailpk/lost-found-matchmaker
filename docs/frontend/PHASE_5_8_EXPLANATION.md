# Phase 5.8 learning guide

## What you implemented

Staff use the same Django session as an ordinary owner. The server checks which organizations the account belongs to and which custody locations it is assigned. A staff page carries the selected organization UUID, but the URL is just a request for that scope. Django verifies the actual current membership and assignment before returning a protected record.

When a belonging is physically received, the receipt API creates the item in the held state. That transaction records the actual custodian and time. The browser keeps the returned UUID so a failed subsequent photo upload does not create a second held item. The receipt, photographs and verification details are separate operations.

## Private media and publication

An original photograph is available only through a guarded staff route. The server prepares a separate derivative that can be moderated. Staff inspect that exact derivative, confirm approval with its current token, and review a public-safe description. The owner sees only the reviewed listing and approved previews.

```mermaid
flowchart TD
    Receipt["Held physical receipt"] --> Original["Private photograph"]
    Original --> Prepare["Prepare sanitized derivative"]
    Prepare --> Inspect["Inspect and approve preview"]
    Inspect --> Review["Request reviewed public description"]
    Review --> Decision{"Sensitive?"}
    Decision -->|No| Publish["Authorized publish"]
    Decision -->|Yes| Admin["Independent organization administrator"]
    Admin --> Publish
    Publish --> Refresh["Operator refreshes embeddings"]
    Refresh --> Search["Eligible owner matching"]
    Publish --> Withdraw["Withdraw or revoke"]
    Withdraw --> Held["Held and excluded from matching"]
```

The revision UUID identifies the specific public text, approximate location and approved image tokens. Changing details or photographs can invalidate a pending review. The backend checks the current revision and locks records as needed; it rejects stale decisions. A sensitive request must be decided by a different organization administrator.

## AI connection

Image embeddings represent approved images as numerical vectors. The existing CPU refresh command generates eligible missing vectors. The search engine rechecks publication eligibility, including withdrawal. The React UI does not calculate similarity, create embeddings or decide ownership. A candidate result is a suggestion. Human verification is still mandatory before release.

## Interview questions

| Question | Answer |
| --- | --- |
| Why use an explicit org UUID? | Each request identifies the intended organization, while the server independently verifies membership and assignment. |
| Why separate location assignment from membership? | A staff member can belong to an organization but have permission at only selected custody desks. |
| Why does a review use a revision ID? | It prevents an older reviewed description or image set from being approved after it changes. |
| Why use a preview token? | It associates approval with the particular prepared image that the staff member inspected. |
| What does no-store mean? | Sensitive HTTP responses should not be retained by caches. Fresh requests still enforce current authorization. |
| What is partial failure? | Receipt can succeed while upload fails, so the browser must preserve the existing item ID and resume rather than create another item. |
| Why is pagination important? | It bounds list requests, browser memory and image loading. Counts from selected pages must be labeled honestly. |
| Why no automatic publication? | Public data requires explicit human review and eligible current custody, and some items require an independent administrator. |
| Why use a management command for embeddings? | The existing prototype has an explicit operator process; a background worker or readiness API would require new infrastructure and contract review. |
| What removes a withdrawn item from search? | The matching service rechecks current publication, custody and image eligibility before returning candidates. |

Trace a synthetic held item through receipt, moderation and publication. Inspect the request methods and status codes in browser developer tools without copying session secrets, private media or tokens. Compare the public catalog projection with the authorized staff detail endpoint. Try an older publication revision and confirm that server validation protects newer changes.

[Phase report](PHASE_5_8_STAFF_DASHBOARD_AND_INVENTORY_REPORT.md) · [API matrix](API_INTEGRATION_MATRIX.md)
