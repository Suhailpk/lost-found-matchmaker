# Entity–relationship diagrams

The diagrams cover 21 implemented V1 models (19 Phase 3 models plus Phase 4.10 `EmbeddingModelVersion` and `ItemEmbedding`) and two planned future ones (`MatchResult` V2 and `FinderRewardEligibility` V3). A crow's foot means many. A circle indicates an optional end. Multiple lines between two entities indicate distinct foreign keys. The data dictionary covers fields, and the constraints document covers multi-column checks and exact conditional cardinalities. [Mermaid ER syntax](https://mermaid.js.org/syntax/entityRelationshipDiagram)

## Overall

All 23 models are shown, including User. Actor relationships, repeated scope keys and framework permissions are expanded where relevant in the domain diagrams.

```mermaid
erDiagram
    USER ||..o{ ORGANIZATION_MEMBERSHIP : "holds"
    ORGANIZATION ||..o{ ORGANIZATION_MEMBERSHIP : "grants"
    ORGANIZATION ||..o{ LOCATION : "operates"
    ORGANIZATION_MEMBERSHIP ||..o{ STAFF_LOCATION_ASSIGNMENT : "receives"
    LOCATION ||..o{ STAFF_LOCATION_ASSIGNMENT : "scopes"
    ORGANIZATION ||..o{ FOUND_REPORT : "receives"
    ORGANIZATION ||..o{ FOUND_ITEM : "holds"
    LOCATION ||..o{ FOUND_REPORT : "receives intake"
    LOCATION ||..o{ FOUND_ITEM : "holds custody"
    USER ||..o{ FOUND_REPORT : "submits"
    USER ||..o{ LOST_REPORT : "owns"
    CATEGORY ||..o{ FOUND_REPORT : "classifies"
    CATEGORY ||..o{ FOUND_ITEM : "classifies"
    CATEGORY ||..o{ LOST_REPORT : "classifies"
    FOUND_REPORT |o..o| FOUND_ITEM : "becomes"
    FOUND_ITEM ||..o| ITEM_PRIVATE_DETAIL : "has"
    FOUND_ITEM ||..o| PUBLICATION_REVIEW : "has current review"
    CATEGORY ||..o{ PUBLICATION_REVIEW : "classifies"
    LOCATION ||..o{ PUBLICATION_REVIEW : "reviewed custody site"
    FOUND_ITEM |o..o{ ITEM_IMAGE : "has"
    LOST_REPORT |o..o{ ITEM_IMAGE : "has"
    LOST_REPORT ||..o{ LOST_REPORT_LOCATION : "lists"
    LOCATION ||..o{ LOST_REPORT_LOCATION : "is selected in"
    FOUND_ITEM ||..o{ CLAIM : "receives"
    USER ||..o{ CLAIM : "submits"
    LOST_REPORT |o..o{ CLAIM : "supports"
    CLAIM ||..o{ CLAIM_EVIDENCE : "collects"
    CLAIM ||..o{ VERIFICATION_LOG : "records"
    CLAIM ||..o{ HANDOVER : "authorizes"
    FOUND_ITEM ||..o{ HANDOVER : "has attempts"
    FOUND_ITEM |o..o{ DISPUTE_HOLD : "protects item"
    LOST_REPORT |o..o{ DISPUTE_HOLD : "protects report"
    ORGANIZATION ||..o{ AUDIT_LOG : "retains"
    ITEM_IMAGE ||..o{ ITEM_EMBEDDING : "produces"
    EMBEDDING_MODEL_VERSION ||..o{ ITEM_EMBEDDING : "defines"
    EMBEDDING_MODEL_VERSION ||..o{ MATCH_RESULT : "informs"
    LOST_REPORT ||..o{ MATCH_RESULT : "queries"
    FOUND_ITEM ||..o{ MATCH_RESULT : "appears in"
    FOUND_REPORT ||..o| FINDER_REWARD_ELIGIBILITY : "qualifies for"
    AUDIT_LOG ||..o{ FINDER_REWARD_ELIGIBILITY : "verifies custody"
    AUDIT_LOG |o..o{ FINDER_REWARD_ELIGIBILITY : "confirms recovery"
```

## Accounts

User is the existing account. The same account can act in multiple roles through its relationships. Built-in Django group and permission tables are outside the domain model count.

```mermaid
erDiagram
    USER ||..o{ ORGANIZATION_MEMBERSHIP : "holds"
    USER ||..o{ FOUND_REPORT : "reports a find"
    USER ||..o{ FOUND_ITEM : "receives custody"
    USER ||..o{ PUBLICATION_REVIEW : "requests"
    USER |o..o{ PUBLICATION_REVIEW : "decides"
    USER |o..o{ PUBLICATION_REVIEW : "allows photo exception"
    USER ||..o{ LOST_REPORT : "reports a loss"
    USER ||..o{ CLAIM : "asserts ownership"
    USER |o..o{ CLAIM : "primary reviewer"
    USER |o..o{ CLAIM : "approves"
    USER ||..o{ VERIFICATION_LOG : "records a decision"
    USER |o..o{ HANDOVER : "completes"
    USER |o..o{ AUDIT_LOG : "acts"
    USER {
        bigint id PK
        string username UK
        string email UK
        boolean is_active
    }
```

## Organizations

The assignment connects a Location to a membership within the same organization. A staff user can have independent memberships and assignments in multiple organizations.

```mermaid
erDiagram
    ORGANIZATION ||..o{ LOCATION : "operates"
    ORGANIZATION ||..o{ ORGANIZATION_MEMBERSHIP : "grants access"
    USER ||..o{ ORGANIZATION_MEMBERSHIP : "holds"
    ORGANIZATION ||..o{ STAFF_LOCATION_ASSIGNMENT : "scopes"
    ORGANIZATION_MEMBERSHIP ||..o{ STAFF_LOCATION_ASSIGNMENT : "receives"
    LOCATION ||..o{ STAFF_LOCATION_ASSIGNMENT : "scopes"
```

## Inventory

A report can have zero items while pending or rejected. A direct staff intake item has no report. Each ItemImage has exactly one of the two possible parents. An open lost report has at least one selected location, while a draft can have none. A single private owner report can link to locations in different participating organizations.

```mermaid
erDiagram
    ORGANIZATION ||..o{ FOUND_REPORT : "receives"
    ORGANIZATION ||..o{ FOUND_ITEM : "holds"
    USER ||..o{ FOUND_REPORT : "submits"
    USER |o..o{ FOUND_REPORT : "reviews"
    USER ||..o{ FOUND_ITEM : "receives custody"
    USER ||..o{ LOST_REPORT : "owns"
    LOCATION ||..o{ FOUND_REPORT : "receives intake"
    LOCATION |o..o{ FOUND_REPORT : "is discovery site"
    LOCATION |o..o{ FOUND_ITEM : "is discovery site"
    LOCATION ||..o{ FOUND_ITEM : "holds custody"
    CATEGORY ||..o{ FOUND_REPORT : "classifies"
    CATEGORY ||..o{ FOUND_ITEM : "classifies"
    CATEGORY ||..o{ LOST_REPORT : "classifies"
    FOUND_REPORT |o..o| FOUND_ITEM : "becomes"
    FOUND_ITEM ||..o| ITEM_PRIVATE_DETAIL : "has"
    FOUND_ITEM ||..o| PUBLICATION_REVIEW : "has current review"
    CATEGORY ||..o{ PUBLICATION_REVIEW : "classifies"
    LOCATION ||..o{ PUBLICATION_REVIEW : "reviewed custody site"
    FOUND_ITEM |o..o{ ITEM_IMAGE : "has"
    LOST_REPORT |o..o{ ITEM_IMAGE : "has"
    LOST_REPORT ||..o{ LOST_REPORT_LOCATION : "lists"
    LOCATION ||..o{ LOST_REPORT_LOCATION : "is selected in"
```

## Claims

Multiple claimants can assert ownership of the same item. Each item can have multiple historical approvals and attempts, with at most one approved claim and at most one completed handover.

```mermaid
erDiagram
    ORGANIZATION ||..o{ CLAIM : "scopes"
    ORGANIZATION ||..o{ HANDOVER : "scopes"
    FOUND_ITEM ||..o{ CLAIM : "receives"
    USER ||..o{ CLAIM : "submits"
    USER |o..o{ CLAIM : "primary reviewer"
    USER |o..o{ CLAIM : "approves"
    LOST_REPORT |o..o{ CLAIM : "supports"
    CLAIM ||..o{ CLAIM_EVIDENCE : "collects"
    CLAIM ||..o{ VERIFICATION_LOG : "records"
    USER ||..o{ VERIFICATION_LOG : "decides"
    CLAIM ||..o{ HANDOVER : "authorizes"
    FOUND_ITEM ||..o{ HANDOVER : "has attempts"
    LOCATION ||..o{ HANDOVER : "hosts"
    USER |o..o{ HANDOVER : "completes"
```

## Operations

Each dispute hold targets exactly one item or one private report. An optional claim link can extend protection to related records without granting access. Release only closes that hold.

```mermaid
erDiagram
    FOUND_ITEM |o..o{ DISPUTE_HOLD : "item scope"
    LOST_REPORT |o..o{ DISPUTE_HOLD : "owner scope"
    USER ||..o{ DISPUTE_HOLD : "places"
    USER |o..o{ DISPUTE_HOLD : "releases"
```

## Audit

The actor may be absent for system actions. An audit subject is an internal historical reference that can outlive business data.

```mermaid
erDiagram
    ORGANIZATION ||..o{ AUDIT_LOG : "retains"
    USER |o..o{ AUDIT_LOG : "acts"
    AUDIT_LOG {
        bigint id PK
        bigint organization_id FK
        bigint actor_id FK
        string action
        string subject_type
        bigint subject_id
    }
```

## Matching (V1 embeddings implemented in Phase 4.10, V2 result history planned)

V1 implements `EmbeddingModelVersion` and `ItemEmbedding` in PostgreSQL 16 (`matching/0001`–`0003`). V2 plans persistent `MatchResult` history. A result points to an owner-scoped report and one eligible public found item. Its organization describes the candidate, with no access grant to the report.

```mermaid
erDiagram
    ITEM_IMAGE ||..o{ ITEM_EMBEDDING : "produces"
    EMBEDDING_MODEL_VERSION ||..o{ ITEM_EMBEDDING : "defines"
    EMBEDDING_MODEL_VERSION ||..o{ MATCH_RESULT : "informs"
    ORGANIZATION ||..o{ MATCH_RESULT : "scopes"
    LOST_REPORT ||..o{ MATCH_RESULT : "queries"
    FOUND_ITEM ||..o{ MATCH_RESULT : "appears in"
    EMBEDDING_MODEL_VERSION {
        bigint id PK
        string code UK
        string model_name
        string model_revision
        string artifact_digest
        string preprocessing_version
        int dimensions
        string numeric_dtype
        string normalization
    }
    ITEM_EMBEDDING {
        bigint id PK
        bigint image_id FK
        bigint model_version_id FK
        string input_digest
        uuid publication_revision
        uuid preview_token
        float8_array vector
        string status
        int attempts
    }
```

## Reward eligibility (V3)

Eligibility belongs to a credited report. Custody and recovery events support separate reward stages in one eligibility case.

```mermaid
erDiagram
    FOUND_REPORT ||..o| FINDER_REWARD_ELIGIBILITY : "qualifies for"
    AUDIT_LOG ||..o{ FINDER_REWARD_ELIGIBILITY : "verifies custody"
    AUDIT_LOG |o..o{ FINDER_REWARD_ELIGIBILITY : "confirms recovery"
    USER |o..o{ FINDER_REWARD_ELIGIBILITY : "reviews"
```
