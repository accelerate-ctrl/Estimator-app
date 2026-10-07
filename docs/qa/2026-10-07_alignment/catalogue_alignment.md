# The catalogue aligned to the productised offerings — evaluated per Scope Item (2026-10-07 12:59 UTC)

Produced by `qa/offering_map/alignment_report.py` (read only; the approved state and the alignment are simulated inside a rolled-back transaction, approving exactly what `infra/scripts/approve_seeded_bridges.sh` approves plus every offering decision, then running the alignment exactly as `POST /offering-review/alignment` runs it). PLAN.md §38.

**What is aligned.** The reviewed offering decision is the mapping of record (§37). For every approved DELIVERS link whose catalogue twin the catalogue's own sub-capability matrix does not reach, the alignment writes an APPROVED commercial inclusion in `mapping.scope_item_offering_exception` — the schema of record's one lever for commercial membership to deviate from the derivation — under the reviewer's name, with the offering of record as the rationale. After it, the catalogue reaches every offering of record for every productised item, and `v_dq_catalogue_to_align` is empty.

**What is measured, and not changed.** For every item: the sub-capabilities it addresses on the capability rail (through the reviewed Platform and Group bridges) against the sub-capabilities the offering's catalogue matrix (`offref.offering_l2_link`) lists for its twin. SUPPORTED: every one is listed. PARTIAL: some are. UNSUPPORTED: none is. NO_SUB_CAPABILITY: the item addresses none. This is the accuracy of the alignment, and it is the catalogue steward's worklist: the matrix or the bridges are what to adjust, later, from the tables below.

## Result

**All hard gates pass.**

| Gate | Result |
|---|---|
| A1 after the alignment the catalogue reaches every offering of record | pass |
| A2 the alignment is idempotent | pass |
| A3 the accuracy of every item is unchanged by the alignment | pass |
| A4 offering.v_integrity_violations empty | pass |

## Totals (approved state)

| Figure | Before the alignment | After |
|---|---|---|
| published Scope Items | 387 | 387 |
| approved productised decisions (items of record) | 257 | 257 |
| reached by the matrix / by inclusion / not reached | 109 / 0 / 148 | 109 / 148 / 0 |
| inclusions written / re-approved / retired by the alignment | — | 166 / 0 / 0 |
| approved INCLUDE exceptions after | — | 166 |
| accuracy SUPPORTED / PARTIAL / UNSUPPORTED / NO_SUB_CAPABILITY | 83 / 47 / 123 / 4 | 83 / 47 / 123 / 4 |
| accuracy (% of items of record SUPPORTED) | 32.3 | 32.3 |

## Per offering of record (after the alignment)

| Offering | Catalogue twin | Items | Supported | Partial | Unsupported | No sub-cap | Accuracy % | Matrix | Inclusion | Not reached | Sub-capabilities the twin's matrix does not list |
|---|---|---|---|---|---|---|---|---|---|---|---|
| OFF-PCE Personalized Customer Engagement | OFF-PERSONALIZED-ENGAGEMENT | 98 | 19 | 28 | 51 | 0 | 19.4 | 40 | 58 | 0 | P1C2.5.4 Data Privacy Governance; P2C1.2.1 Website Quality; P2C1.2.3 Paid Search (SEM); P2C1.2.5 Email Marketing; P2C1.2.6 SMS & Mobile Marketing; P2C1.3.1 Content Strategy; P2C1.4.1 Lead Capture Forms; P2C1.4.3 Lead Scoring & Qualification; P2C1.4.6 CRM Integration; P2C1.5.1 Marketing Automation Platform; P2C1.5.6 Cross-Channel Orchestration; P2C1.5.7 GenAI Content Generation; P2C1.6.2 Attribution Modeling; P2C1.6.3 A/B Testing; P2C1.6.5 Marketing Dashboards; P2C1.6.7 Predictive Analytics; P2C1.7.2 Consent Management; P2C1.7.3 Regulatory Compliance (TCPA/CAN-SPAM/CASL); P2C1.7.4 Fair Lending Compliance; P2C3.4.1 Customer Context Visibility (360); P2C4.1.1 Customer Data Foundation (CDP); P2C4.1.2 Behavioral Data Capture; P2C4.2.1 Next Best Action (NBA); P2C4.2.2 Real-Time Decisioning; P2C4.3.1 Proactive Financial Guidance; P2C4.5.1 Product Propensity Modeling; P2C4.7.3 Preference Management; P4C1.3.6 Event-Driven Data Architecture; P4C1.5.3 Audience Segmentation & Activation; P4C2.6.3 Semantic Layer & Metrics Platform |
| OFF-DMOD Data Modernization | OFF-DATA-MOD | 58 | 29 | 19 | 10 | 0 | 50.0 | 37 | 21 | 0 | P1C2.5.4 Data Privacy Governance; P2C3.4.1 Customer Context Visibility (360); P2C4.1.1 Customer Data Foundation (CDP); P2C4.1.2 Behavioral Data Capture; P2C4.1.3 External Data Integration; P2C4.2.2 Real-Time Decisioning; P4C1.3.3 Real-Time (Zero-Copy) Integration; P4C1.3.6 Event-Driven Data Architecture; P4C1.5.5 Cross-Domain Data Sharing Enablement; P4C1.5.6 Governed Federation of External Data Sources; P4C1.8.3 Data Segregation & Security Controls; P4C2.6.3 Semantic Layer & Metrics Platform |
| OFF-FSCP Financial Services Customer Platform | OFF-FSC-PLATFORM | 57 | 9 | 0 | 48 | 0 | 15.8 | 4 | 53 | 0 | P2C1.4.1 Lead Capture Forms; P2C1.4.3 Lead Scoring & Qualification; P2C1.4.4 Lead Routing; P2C1.4.8 Sales Process & Opportunity Configuration; P2C1.6.7 Predictive Analytics; P2C1.8.5 Referral Program Management; P2C2.2.10 Application Flow Screen Configuration; P2C3.4.1 Customer Context Visibility (360); P2C3.4.3 Unified Interaction History; P2C4.2.1 Next Best Action (NBA); P3C1.5.1 Workflow Design & Orchestration; P4C1.3.6 Event-Driven Data Architecture; P4C3.1.1 EA Framework & Governance; P4C3.3.4 API Lifecycle Management |
| OFF-DAO Digital Account Opening & Onboarding | OFF-DAO | 37 | 15 | 0 | 22 | 0 | 40.5 | 1 | 36 | 0 | P2C2.2.10 Application Flow Screen Configuration; P2C3.2.1 Digital Self-Service Coverage; P2C3.4.1 Customer Context Visibility (360); P2C4.2.5 Content Personalization; P3C1.4.4 Document Generation; P3C1.5.1 Workflow Design & Orchestration; P4C3.1.1 EA Framework & Governance; P4C3.3.4 API Lifecycle Management |
| OFF-CCM Contact Center Modernization | OFF-CONTACT-CENTER | 28 | 26 | 0 | 2 | 0 | 92.9 | 22 | 6 | 0 | P2C2.2.10 Application Flow Screen Configuration; P2C3.6.1 Unified Agent Desktop |
| OFF-AGW Agentic Workforce | OFF-AGENTIC-WORKFORCE | 20 | 16 | 0 | 1 | 3 | 80.0 | 15 | 5 | 0 | P4C3.3.5 API Security & Gateway Controls |
| OFF-DLP Digital Lending Platform | OFF-DIGITAL-LENDING | 7 | 6 | 0 | 1 | 0 | 85.7 | 2 | 5 | 0 | P3C1.4.4 Document Generation |
| OFF-SPOG Salesforce Platform Optimization & Governance | OFF-SF-OPT | 5 | 0 | 1 | 2 | 2 | 0.0 | 1 | 4 | 0 | P4C3.3.4 API Lifecycle Management |

## The catalogue adjustment, by sub-capability

Sub-capabilities that delivered items address and that no offering-of-record twin's matrix lists — each row is one matrix line (or one bridge) for the steward to look at.

| Sub-capability | Offerings of record whose items address it | Items |
|---|---|---|
| P2C3.4.1 Customer Context Visibility (360) | OFF-DAO, OFF-DMOD, OFF-FSCP, OFF-PCE | 33 |
| P2C4.2.2 Real-Time Decisioning | OFF-DMOD, OFF-PCE | 22 |
| P2C1.6.2 Attribution Modeling | OFF-PCE | 16 |
| P2C1.6.5 Marketing Dashboards | OFF-PCE | 14 |
| P2C1.2.5 Email Marketing | OFF-PCE | 11 |
| P2C3.2.1 Digital Self-Service Coverage | OFF-DAO | 11 |
| P2C1.5.1 Marketing Automation Platform | OFF-PCE | 9 |
| P2C1.5.7 GenAI Content Generation | OFF-PCE | 6 |
| P2C4.1.1 Customer Data Foundation (CDP) | OFF-DMOD, OFF-PCE | 6 |
| P2C4.2.1 Next Best Action (NBA) | OFF-FSCP, OFF-PCE | 6 |
| P2C1.4.3 Lead Scoring & Qualification | OFF-FSCP, OFF-PCE | 5 |
| P4C1.3.3 Real-Time (Zero-Copy) Integration | OFF-DMOD | 5 |
| P4C1.8.3 Data Segregation & Security Controls | OFF-DMOD | 5 |
| P2C1.5.6 Cross-Channel Orchestration | OFF-PCE | 4 |
| P2C2.2.10 Application Flow Screen Configuration | OFF-CCM, OFF-DAO, OFF-FSCP | 4 |
| P2C4.1.3 External Data Integration | OFF-DMOD | 4 |
| P4C1.5.6 Governed Federation of External Data Sources | OFF-DMOD | 4 |
| P4C3.3.4 API Lifecycle Management | OFF-DAO, OFF-FSCP, OFF-SPOG | 4 |
| P2C1.2.6 SMS & Mobile Marketing | OFF-PCE | 3 |
| P2C1.3.1 Content Strategy | OFF-PCE | 3 |
| P2C1.4.4 Lead Routing | OFF-FSCP | 3 |
| P2C1.4.8 Sales Process & Opportunity Configuration | OFF-FSCP | 3 |
| P2C1.6.7 Predictive Analytics | OFF-FSCP, OFF-PCE | 3 |
| P2C4.1.2 Behavioral Data Capture | OFF-DMOD, OFF-PCE | 3 |
| P3C1.5.1 Workflow Design & Orchestration | OFF-DAO, OFF-FSCP | 3 |
| P4C1.3.6 Event-Driven Data Architecture | OFF-DMOD, OFF-FSCP, OFF-PCE | 3 |
| P4C2.6.3 Semantic Layer & Metrics Platform | OFF-DMOD, OFF-PCE | 3 |
| P1C2.5.4 Data Privacy Governance | OFF-DMOD, OFF-PCE | 2 |
| P2C1.2.3 Paid Search (SEM) | OFF-PCE | 2 |
| P2C1.4.1 Lead Capture Forms | OFF-FSCP, OFF-PCE | 2 |
| P2C1.4.6 CRM Integration | OFF-PCE | 2 |
| P2C1.7.2 Consent Management | OFF-PCE | 2 |
| P2C1.7.3 Regulatory Compliance (TCPA/CAN-SPAM/CASL) | OFF-PCE | 2 |
| P2C1.7.4 Fair Lending Compliance | OFF-PCE | 2 |
| P2C3.4.3 Unified Interaction History | OFF-FSCP | 2 |
| P2C4.3.1 Proactive Financial Guidance | OFF-PCE | 2 |
| P2C4.7.3 Preference Management | OFF-PCE | 2 |
| P4C1.5.5 Cross-Domain Data Sharing Enablement | OFF-DMOD | 2 |
| P2C1.2.1 Website Quality | OFF-PCE | 1 |
| P2C1.6.3 A/B Testing | OFF-PCE | 1 |
| P2C1.8.5 Referral Program Management | OFF-FSCP | 1 |
| P2C3.6.1 Unified Agent Desktop | OFF-CCM | 1 |
| P2C4.2.5 Content Personalization | OFF-DAO | 1 |
| P2C4.5.1 Product Propensity Modeling | OFF-PCE | 1 |
| P3C1.4.4 Document Generation | OFF-DAO, OFF-DLP | 1 |
| P4C1.5.3 Audience Segmentation & Activation | OFF-PCE | 1 |
| P4C3.1.1 EA Framework & Governance | OFF-DAO, OFF-FSCP | 1 |
| P4C3.3.5 API Security & Gateway Controls | OFF-AGW | 1 |

## Every published Scope Item (after the alignment)

Which offerings it offers (the offerings of record, primary first; `—` for an item that is enabling, a delivery service, a gap or undecided), which sub-capabilities it addresses, how the catalogue reaches the offerings, and the accuracy.

| Scope Item | Platform · Group | Decision | Offers | Addresses (sub-capabilities) | Not in the matrix | Reach | Accuracy |
|---|---|---|---|---|---|---|---|
| SI-AGF-001 | Agentforce · Agentforce | PRODUCTISED | OFF-AGW | P4C2.7.4 Agent Control Plane & Action Governance | — | MATRIX | SUPPORTED |
| SI-AGF-002 | Agentforce · Agentforce | PRODUCTISED | OFF-AGW, OFF-DMOD | P4C1.3.5 Unstructured Data Support; P4C2.8.1 Semantic Search & Retrieval (RAG) | — | MATRIX | SUPPORTED |
| SI-AGF-003 | Agentforce · Agentforce | PRODUCTISED | OFF-AGW, OFF-CCM | P2C3.6.2 Knowledge Management; P4C2.8.1 Semantic Search & Retrieval (RAG) | — | EXCEPTION | SUPPORTED |
| SI-AGF-004 | Agentforce · Agentforce | PRODUCTISED | OFF-AGW | P4C2.8.1 Semantic Search & Retrieval (RAG) | — | MATRIX | SUPPORTED |
| SI-AGF-005 | Agentforce · Agentforce | PRODUCTISED | OFF-AGW | P4C2.7.1 Assistive AI Agent; P4C2.7.4 Agent Control Plane & Action Governance | — | MATRIX | SUPPORTED |
| SI-AGF-006 | Agentforce · Agentforce | PRODUCTISED | OFF-AGW | P4C2.7.1 Assistive AI Agent; P4C2.7.4 Agent Control Plane & Action Governance | — | MATRIX | SUPPORTED |
| SI-AGF-007 | Agentforce · Agentforce | PRODUCTISED | OFF-AGW | P4C2.7.3 Reasoning Engine & Chain of Thought; P4C2.7.4 Agent Control Plane & Action Governance | — | MATRIX | SUPPORTED |
| SI-AGF-008 | Agentforce · Agentforce | PRODUCTISED | OFF-AGW | P4C2.7.1 Assistive AI Agent | — | MATRIX | SUPPORTED |
| SI-AGF-009 | Agentforce · Agentforce | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-AGF-010 | Agentforce · Agentforce | PRODUCTISED | OFF-AGW | — | — | EXCEPTION | NO_SUB_CAPABILITY |
| SI-AGF-011 | Agentforce · Agentforce | PRODUCTISED | OFF-AGW | — | — | EXCEPTION | NO_SUB_CAPABILITY |
| SI-AGF-012 | Agentforce · Agentforce | PRODUCTISED | OFF-AGW | P4C2.7.1 Assistive AI Agent | — | MATRIX | SUPPORTED |
| SI-AGF-013 | Agentforce · Agentforce | PRODUCTISED | OFF-AGW, OFF-FSCP | P2C3.6.6 Employee Experience Enablement; P4C2.7.1 Assistive AI Agent | — | MATRIX | SUPPORTED |
| SI-AGF-014 | Agentforce · Agentforce | PRODUCTISED | OFF-AGW, OFF-SPOG | — | — | EXCEPTION | NO_SUB_CAPABILITY |
| SI-AGF-015 | Agentforce · Agentforce | PRODUCTISED | OFF-AGW, OFF-CCM | P2C3.2.6 Conversational AI Self-Service; P4C2.7.2 Autonomous AI Agent | — | MATRIX | SUPPORTED |
| SI-AGF-016 | Agentforce · Agentforce | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-AGF-017 | Agentforce · Agentforce | PRODUCTISED | OFF-AGW | P4C2.7.1 Assistive AI Agent; P4C2.7.4 Agent Control Plane & Action Governance | — | MATRIX | SUPPORTED |
| SI-AGF-018 | Agentforce · Agentforce | PRODUCTISED | OFF-AGW | P4C2.7.1 Assistive AI Agent | — | MATRIX | SUPPORTED |
| SI-CHM-001 | Change Management · Change Management Assessment | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-CHM-002 | Change Management · Change Management Assessment | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-CHM-003 | Change Management · Change Management Assessment | PRODUCTISED | OFF-SPOG | — | — | EXCEPTION | NO_SUB_CAPABILITY |
| SI-CHM-004 | Change Management · Change Management Assessment | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-CHM-005 | Change Management · Change Management Assessment | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-CHM-006 | Change Management · Change Management Delivery | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-CHM-007 | Change Management · Change Management Delivery | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-CHM-008 | Change Management · Change Management Delivery | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-CHM-009 | Change Management · Change Management Delivery | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-CHM-010 | Change Management · Change Management Delivery | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-CHM-011 | Change Management · Change Management Delivery | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-DC-001 | Data Cloud · Activation | PRODUCTISED | OFF-DMOD, OFF-PCE | P4C1.5.3 Audience Segmentation & Activation | — | EXCEPTION | SUPPORTED |
| SI-DC-002 | Data Cloud · Activation | PRODUCTISED | OFF-DMOD, OFF-PCE | P4C1.5.3 Audience Segmentation & Activation | — | EXCEPTION | SUPPORTED |
| SI-DC-003 | Data Cloud · Activation | PRODUCTISED | OFF-DMOD, OFF-PCE | P4C1.5.3 Audience Segmentation & Activation | — | EXCEPTION | SUPPORTED |
| SI-DC-004 | Data Cloud · Activation | PRODUCTISED | OFF-DMOD | P4C1.5.3 Audience Segmentation & Activation | — | MATRIX | SUPPORTED |
| SI-DC-005 | Data Cloud · Activation | PRODUCTISED | OFF-DMOD | P4C1.5.3 Audience Segmentation & Activation | — | MATRIX | SUPPORTED |
| SI-DC-006 | Data Cloud · Activation | PRODUCTISED | OFF-PCE, OFF-DMOD | P4C1.5.3 Audience Segmentation & Activation | — | EXCEPTION | SUPPORTED |
| SI-DC-007 | Data Cloud · Activation | PRODUCTISED | OFF-PCE, OFF-DMOD | P2C4.4.3 Journey Orchestration; P4C1.5.3 Audience Segmentation & Activation | — | MATRIX | SUPPORTED |
| SI-DC-008 | Data Cloud · Activation | PRODUCTISED | OFF-PCE, OFF-DMOD | P4C1.5.3 Audience Segmentation & Activation | — | EXCEPTION | SUPPORTED |
| SI-DC-009 | Data Cloud · Analytics & Reporting | ENABLING | — | P4C2.6.3 Semantic Layer & Metrics Platform | P4C2.6.3 | — | NOT_APPLICABLE |
| SI-DC-010 | Data Cloud · Analytics & Reporting | ENABLING | — | P4C1.1.5 Data Literacy & Role-Based Enablement Pathways | P4C1.1.5 | — | NOT_APPLICABLE |
| SI-DC-011 | Data Cloud · Analytics & Reporting | PRODUCTISED | OFF-DMOD | P4C2.6.3 Semantic Layer & Metrics Platform | P4C2.6.3 | EXCEPTION | UNSUPPORTED |
| SI-DC-012 | Data Cloud · CRM Enrichment & Data Actions | PRODUCTISED | OFF-DMOD, OFF-FSCP, OFF-PCE | P2C3.4.1 Customer Context Visibility (360); P4C1.3.6 Event-Driven Data Architecture | P2C3.4.1, P4C1.3.6 | EXCEPTION | UNSUPPORTED |
| SI-DC-013 | Data Cloud · CRM Enrichment & Data Actions | PRODUCTISED | OFF-DMOD, OFF-PCE | P2C3.4.1 Customer Context Visibility (360); P4C1.3.6 Event-Driven Data Architecture | P2C3.4.1, P4C1.3.6 | EXCEPTION | UNSUPPORTED |
| SI-DC-014 | Data Cloud · Data Cloud One (Multi-Org) | PRODUCTISED | OFF-DMOD | P4C1.5.5 Cross-Domain Data Sharing Enablement | P4C1.5.5 | EXCEPTION | UNSUPPORTED |
| SI-DC-015 | Data Cloud · Data Cloud One (Multi-Org) | PRODUCTISED | OFF-DMOD | P4C1.5.5 Cross-Domain Data Sharing Enablement | P4C1.5.5 | EXCEPTION | UNSUPPORTED |
| SI-DC-016 | Data Cloud · Data Modeling & Harmonization | PRODUCTISED | OFF-DMOD | P4C1.3.2 Batch/Bulk Integration Patterns; P4C1.3.4 Canonical Structured Data Support | — | MATRIX | SUPPORTED |
| SI-DC-017 | Data Cloud · Data Modeling & Harmonization | PRODUCTISED | OFF-DMOD | P4C1.3.4 Canonical Structured Data Support; P4C1.4.1 MDM Strategy & Golden Record | — | MATRIX | SUPPORTED |
| SI-DC-018 | Data Cloud · Data Modeling & Harmonization | PRODUCTISED | OFF-DMOD | P4C1.3.4 Canonical Structured Data Support; P4C1.4.1 MDM Strategy & Golden Record | — | MATRIX | SUPPORTED |
| SI-DC-019 | Data Cloud · Data Modeling & Harmonization | PRODUCTISED | OFF-DMOD, OFF-PCE | P4C1.3.4 Canonical Structured Data Support; P4C1.4.2 Identity Resolution & Unified Customer Profile | — | MATRIX | SUPPORTED |
| SI-DC-020 | Data Cloud · Data Modeling & Harmonization | PRODUCTISED | OFF-DMOD | P4C1.3.4 Canonical Structured Data Support; P4C1.3.6 Event-Driven Data Architecture | P4C1.3.6 | MATRIX | PARTIAL |
| SI-DC-021 | Data Cloud · External Source Ingestion | PRODUCTISED | OFF-DMOD | P2C4.1.3 External Data Integration; P4C1.3.2 Batch/Bulk Integration Patterns | P2C4.1.3 | MATRIX | PARTIAL |
| SI-DC-022 | Data Cloud · External Source Ingestion | PRODUCTISED | OFF-DMOD | P2C4.1.3 External Data Integration; P4C1.3.2 Batch/Bulk Integration Patterns | P2C4.1.3 | MATRIX | PARTIAL |
| SI-DC-023 | Data Cloud · External Source Ingestion | PRODUCTISED | OFF-DMOD | P2C4.1.3 External Data Integration; P4C1.3.3 Real-Time (Zero-Copy) Integration | P2C4.1.3, P4C1.3.3 | EXCEPTION | UNSUPPORTED |
| SI-DC-024 | Data Cloud · External Source Ingestion | PRODUCTISED | OFF-DMOD | P2C4.1.3 External Data Integration; P4C1.3.2 Batch/Bulk Integration Patterns | P2C4.1.3 | MATRIX | PARTIAL |
| SI-DC-025 | Data Cloud · External Source Ingestion | PRODUCTISED | OFF-DMOD, OFF-PCE | P2C4.1.2 Behavioral Data Capture | P2C4.1.2 | EXCEPTION | UNSUPPORTED |
| SI-DC-026 | Data Cloud · Foundation & Provisioning | PRODUCTISED | OFF-DMOD | P4C1.1.2 Data Governance Operating Model | — | MATRIX | SUPPORTED |
| SI-DC-027 | Data Cloud · Foundation & Provisioning | PRODUCTISED | OFF-DMOD | P4C1.3.1 Enterprise Data Architecture; P4C1.8.3 Data Segregation & Security Controls | P4C1.8.3 | MATRIX | PARTIAL |
| SI-DC-028 | Data Cloud · Foundation & Provisioning | PRODUCTISED | OFF-DMOD | P4C1.3.1 Enterprise Data Architecture; P4C1.8.3 Data Segregation & Security Controls | P4C1.8.3 | MATRIX | PARTIAL |
| SI-DC-029 | Data Cloud · Foundation & Provisioning | PRODUCTISED | OFF-DMOD | P4C1.8.3 Data Segregation & Security Controls | P4C1.8.3 | EXCEPTION | UNSUPPORTED |
| SI-DC-030 | Data Cloud · Foundation & Provisioning | PRODUCTISED | OFF-DMOD | P4C1.3.1 Enterprise Data Architecture; P4C1.8.3 Data Segregation & Security Controls | P4C1.8.3 | MATRIX | PARTIAL |
| SI-DC-031 | Data Cloud · Foundation & Provisioning | PRODUCTISED | OFF-DMOD | P4C1.3.1 Enterprise Data Architecture; P4C1.8.3 Data Segregation & Security Controls | P4C1.8.3 | MATRIX | PARTIAL |
| SI-DC-032 | Data Cloud · Foundation & Provisioning | ENABLING | — | P4C1.3.1 Enterprise Data Architecture; P4C1.8.3 Data Segregation & Security Controls | P4C1.3.1, P4C1.8.3 | — | NOT_APPLICABLE |
| SI-DC-033 | Data Cloud · Governance, Consent & Privacy | PRODUCTISED | OFF-PCE | P4C1.5.3 Audience Segmentation & Activation; P4C1.8.6 Consent Lifecycle Management | P4C1.5.3 | MATRIX | PARTIAL |
| SI-DC-034 | Data Cloud · Governance, Consent & Privacy | PRODUCTISED | OFF-PCE | P1C2.5.4 Data Privacy Governance; P4C1.8.6 Consent Lifecycle Management | P1C2.5.4 | MATRIX | PARTIAL |
| SI-DC-035 | Data Cloud · Governance, Consent & Privacy | PRODUCTISED | OFF-DMOD | P1C2.5.4 Data Privacy Governance; P1C2.5.5 Data Classification | P1C2.5.4 | MATRIX | PARTIAL |
| SI-DC-036 | Data Cloud · Governance, Consent & Privacy | PRODUCTISED | OFF-PCE, OFF-DMOD | P4C1.8.2 Privacy by Design & Data Minimization; P4C1.8.6 Consent Lifecycle Management | — | MATRIX | SUPPORTED |
| SI-DC-037 | Data Cloud · Identity Resolution | PRODUCTISED | OFF-DMOD, OFF-FSCP | P4C1.4.2 Identity Resolution & Unified Customer Profile | — | MATRIX | SUPPORTED |
| SI-DC-038 | Data Cloud · Identity Resolution | PRODUCTISED | OFF-DMOD | P4C1.4.2 Identity Resolution & Unified Customer Profile | — | MATRIX | SUPPORTED |
| SI-DC-039 | Data Cloud · Identity Resolution | PRODUCTISED | OFF-DMOD | P4C1.4.2 Identity Resolution & Unified Customer Profile | — | MATRIX | SUPPORTED |
| SI-DC-040 | Data Cloud · Identity Resolution | PRODUCTISED | OFF-DMOD | P4C1.4.2 Identity Resolution & Unified Customer Profile | — | MATRIX | SUPPORTED |
| SI-DC-041 | Data Cloud · Insights | PRODUCTISED | OFF-DMOD, OFF-PCE | P4C2.6.3 Semantic Layer & Metrics Platform | P4C2.6.3 | EXCEPTION | UNSUPPORTED |
| SI-DC-042 | Data Cloud · Insights | PRODUCTISED | OFF-DMOD, OFF-PCE | P2C4.2.2 Real-Time Decisioning; P4C2.6.3 Semantic Layer & Metrics Platform | P2C4.2.2, P4C2.6.3 | EXCEPTION | UNSUPPORTED |
| SI-DC-043 | Data Cloud · Salesforce Source Ingestion | PRODUCTISED | OFF-DMOD | P2C4.1.1 Customer Data Foundation (CDP); P4C1.3.2 Batch/Bulk Integration Patterns | P2C4.1.1 | MATRIX | PARTIAL |
| SI-DC-044 | Data Cloud · Salesforce Source Ingestion | PRODUCTISED | OFF-DMOD | P2C4.1.1 Customer Data Foundation (CDP); P4C1.3.2 Batch/Bulk Integration Patterns | P2C4.1.1 | MATRIX | PARTIAL |
| SI-DC-045 | Data Cloud · Salesforce Source Ingestion | PRODUCTISED | OFF-DMOD | P2C3.4.1 Customer Context Visibility (360); P4C1.3.2 Batch/Bulk Integration Patterns | P2C3.4.1 | MATRIX | PARTIAL |
| SI-DC-046 | Data Cloud · Salesforce Source Ingestion | PRODUCTISED | OFF-DMOD | P2C4.1.1 Customer Data Foundation (CDP); P4C1.3.2 Batch/Bulk Integration Patterns | P2C4.1.1 | MATRIX | PARTIAL |
| SI-DC-047 | Data Cloud · Salesforce Source Ingestion | PRODUCTISED | OFF-DMOD | P2C4.1.1 Customer Data Foundation (CDP); P4C1.3.2 Batch/Bulk Integration Patterns | P2C4.1.1 | MATRIX | PARTIAL |
| SI-DC-048 | Data Cloud · Segmentation | PRODUCTISED | OFF-DMOD, OFF-PCE | P2C1.1.2 Audience Segmentation; P4C1.5.3 Audience Segmentation & Activation | — | MATRIX | SUPPORTED |
| SI-DC-049 | Data Cloud · Segmentation | PRODUCTISED | OFF-DMOD, OFF-PCE | P2C4.2.2 Real-Time Decisioning; P4C1.5.3 Audience Segmentation & Activation | P2C4.2.2 | EXCEPTION | PARTIAL |
| SI-DC-050 | Data Cloud · Segmentation | PRODUCTISED | OFF-DMOD, OFF-PCE | P2C1.1.2 Audience Segmentation; P4C1.5.3 Audience Segmentation & Activation | — | MATRIX | SUPPORTED |
| SI-DC-051 | Data Cloud · Unstructured Data & AI Grounding | PRODUCTISED | OFF-AGW, OFF-DMOD | P4C1.3.5 Unstructured Data Support; P4C2.8.1 Semantic Search & Retrieval (RAG) | — | MATRIX | SUPPORTED |
| SI-DC-052 | Data Cloud · Unstructured Data & AI Grounding | PRODUCTISED | OFF-AGW, OFF-DMOD | P4C1.3.5 Unstructured Data Support; P4C2.8.1 Semantic Search & Retrieval (RAG) | — | MATRIX | SUPPORTED |
| SI-DC-053 | Data Cloud · Unstructured Data & AI Grounding | PRODUCTISED | OFF-AGW, OFF-DMOD | P4C1.3.5 Unstructured Data Support; P4C2.8.1 Semantic Search & Retrieval (RAG) | — | MATRIX | SUPPORTED |
| SI-DC-054 | Data Cloud · Zero-Copy & Data Federation | PRODUCTISED | OFF-DMOD | P4C1.3.3 Real-Time (Zero-Copy) Integration; P4C1.5.6 Governed Federation of External Data Sources; P4C2.6.4 Data Virtualization & Federation | P4C1.3.3, P4C1.5.6 | MATRIX | PARTIAL |
| SI-DC-055 | Data Cloud · Zero-Copy & Data Federation | PRODUCTISED | OFF-DMOD | P4C1.3.3 Real-Time (Zero-Copy) Integration; P4C1.5.6 Governed Federation of External Data Sources; P4C2.6.4 Data Virtualization & Federation | P4C1.3.3, P4C1.5.6 | MATRIX | PARTIAL |
| SI-DC-056 | Data Cloud · Zero-Copy & Data Federation | PRODUCTISED | OFF-DMOD | P4C1.3.3 Real-Time (Zero-Copy) Integration; P4C1.5.6 Governed Federation of External Data Sources; P4C2.6.4 Data Virtualization & Federation | P4C1.3.3, P4C1.5.6 | MATRIX | PARTIAL |
| SI-DC-057 | Data Cloud · Zero-Copy & Data Federation | PRODUCTISED | OFF-DMOD | P4C1.3.3 Real-Time (Zero-Copy) Integration; P4C1.5.6 Governed Federation of External Data Sources; P4C2.6.4 Data Virtualization & Federation | P4C1.3.3, P4C1.5.6 | MATRIX | PARTIAL |
| SI-DMG-001 | Data Migration · Data Migration | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-EXP-001 | Experience Cloud · Experience Cloud | PRODUCTISED | OFF-DAO | P2C3.2.1 Digital Self-Service Coverage; P2C4.2.5 Content Personalization | P2C3.2.1, P2C4.2.5 | EXCEPTION | UNSUPPORTED |
| SI-EXP-002 | Experience Cloud · Experience Cloud | PRODUCTISED | OFF-DAO | P2C3.2.1 Digital Self-Service Coverage | P2C3.2.1 | EXCEPTION | UNSUPPORTED |
| SI-EXP-003 | Experience Cloud · Experience Cloud | ENABLING | — | P2C3.2.1 Digital Self-Service Coverage | P2C3.2.1 | — | NOT_APPLICABLE |
| SI-EXP-004 | Experience Cloud · Experience Cloud | PRODUCTISED | OFF-DAO | P2C3.2.1 Digital Self-Service Coverage | P2C3.2.1 | EXCEPTION | UNSUPPORTED |
| SI-EXP-005 | Experience Cloud · Experience Cloud | ENABLING | — | P2C3.2.8 Portal User Provisioning & Access Management | P2C3.2.8 | — | NOT_APPLICABLE |
| SI-EXP-006 | Experience Cloud · Experience Cloud | PRODUCTISED | OFF-DAO | P2C3.2.1 Digital Self-Service Coverage | P2C3.2.1 | EXCEPTION | UNSUPPORTED |
| SI-EXP-007 | Experience Cloud · Experience Cloud | PRODUCTISED | OFF-DAO | P2C3.2.1 Digital Self-Service Coverage | P2C3.2.1 | EXCEPTION | UNSUPPORTED |
| SI-EXP-008 | Experience Cloud · Experience Cloud | PRODUCTISED | OFF-DAO | P2C3.2.1 Digital Self-Service Coverage | P2C3.2.1 | EXCEPTION | UNSUPPORTED |
| SI-EXP-009 | Experience Cloud · Experience Cloud | PRODUCTISED | OFF-DAO | P2C3.2.1 Digital Self-Service Coverage | P2C3.2.1 | EXCEPTION | UNSUPPORTED |
| SI-EXP-010 | Experience Cloud · Experience Cloud | PRODUCTISED | OFF-DAO | P2C3.2.1 Digital Self-Service Coverage | P2C3.2.1 | EXCEPTION | UNSUPPORTED |
| SI-EXP-011 | Experience Cloud · Experience Cloud | ENABLING | — | P2C3.2.1 Digital Self-Service Coverage | P2C3.2.1 | — | NOT_APPLICABLE |
| SI-EXP-012 | Experience Cloud · Experience Cloud | PRODUCTISED | OFF-DAO | P2C3.2.1 Digital Self-Service Coverage | P2C3.2.1 | EXCEPTION | UNSUPPORTED |
| SI-EXP-013 | Experience Cloud · Experience Cloud | PRODUCTISED | OFF-DAO | P2C3.2.1 Digital Self-Service Coverage | P2C3.2.1 | EXCEPTION | UNSUPPORTED |
| SI-EXP-014 | Experience Cloud · Experience Cloud | ENABLING | — | P2C3.2.1 Digital Self-Service Coverage | P2C3.2.1 | — | NOT_APPLICABLE |
| SI-EXP-015 | Experience Cloud · Experience Cloud | PRODUCTISED | OFF-DAO | P2C3.2.1 Digital Self-Service Coverage | P2C3.2.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-001 | Financial Services Cloud · Accounts & Contacts | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-002 | Financial Services Cloud · Accounts & Contacts | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-003 | Financial Services Cloud · Accounts & Contacts | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-004 | Financial Services Cloud · Accounts & Contacts | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-005 | Financial Services Cloud · Action Plans | PRODUCTISED | OFF-FSCP, OFF-DAO | P3C1.5.1 Workflow Design & Orchestration | P3C1.5.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-006 | Financial Services Cloud · Action Plans | PRODUCTISED | OFF-FSCP, OFF-DAO | P3C1.5.1 Workflow Design & Orchestration | P3C1.5.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-007 | Financial Services Cloud · Apps & Consoles | ENABLING | — | P2C3.6.1 Unified Agent Desktop | P2C3.6.1 | — | NOT_APPLICABLE |
| SI-FSC-008 | Financial Services Cloud · Apps & Consoles | ENABLING | — | P2C3.2.2 Mobile App Experience | P2C3.2.2 | — | NOT_APPLICABLE |
| SI-FSC-009 | Financial Services Cloud · Case Management | PRODUCTISED | OFF-CCM | P2C3.6.1 Unified Agent Desktop | P2C3.6.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-010 | Financial Services Cloud · Case Management | PRODUCTISED | OFF-CCM | P2C3.5.1 Case Intake & Classification; P2C3.5.7 Service Process Configuration & Routing | — | MATRIX | SUPPORTED |
| SI-FSC-011 | Financial Services Cloud · Case Management | PRODUCTISED | OFF-CCM | P2C3.5.1 Case Intake & Classification; P2C3.5.7 Service Process Configuration & Routing | — | MATRIX | SUPPORTED |
| SI-FSC-012 | Financial Services Cloud · Case Management | PRODUCTISED | OFF-CCM | P2C3.5.1 Case Intake & Classification; P2C3.5.7 Service Process Configuration & Routing | — | MATRIX | SUPPORTED |
| SI-FSC-013 | Financial Services Cloud · Case Management | PRODUCTISED | OFF-CCM, OFF-DAO, OFF-DLP | P2C3.5.1 Case Intake & Classification; P2C3.5.7 Service Process Configuration & Routing | — | EXCEPTION | SUPPORTED |
| SI-FSC-014 | Financial Services Cloud · Case Management | PRODUCTISED | OFF-CCM, OFF-DAO | P2C3.5.1 Case Intake & Classification; P2C3.5.7 Service Process Configuration & Routing | — | EXCEPTION | SUPPORTED |
| SI-FSC-015 | Financial Services Cloud · Case Management | PRODUCTISED | OFF-CCM | P2C3.5.1 Case Intake & Classification; P2C3.5.7 Service Process Configuration & Routing | — | MATRIX | SUPPORTED |
| SI-FSC-016 | Financial Services Cloud · Case Management | PRODUCTISED | OFF-CCM, OFF-DAO | P2C3.5.1 Case Intake & Classification; P2C3.5.7 Service Process Configuration & Routing | — | EXCEPTION | SUPPORTED |
| SI-FSC-017 | Financial Services Cloud · Case Management | PRODUCTISED | OFF-CCM | P2C3.5.1 Case Intake & Classification; P2C3.5.7 Service Process Configuration & Routing | — | MATRIX | SUPPORTED |
| SI-FSC-018 | Financial Services Cloud · Case Management | PRODUCTISED | OFF-CCM | P2C3.5.1 Case Intake & Classification | — | MATRIX | SUPPORTED |
| SI-FSC-019 | Financial Services Cloud · Case Management | PRODUCTISED | OFF-CCM | P2C3.5.1 Case Intake & Classification; P2C3.5.7 Service Process Configuration & Routing | — | MATRIX | SUPPORTED |
| SI-FSC-020 | Financial Services Cloud · Case Management | PRODUCTISED | OFF-CCM | P2C3.5.1 Case Intake & Classification; P2C3.5.7 Service Process Configuration & Routing | — | MATRIX | SUPPORTED |
| SI-FSC-021 | Financial Services Cloud · Case Management | DELIVERY_SERVICE | — | P2C3.5.1 Case Intake & Classification; P2C3.5.7 Service Process Configuration & Routing | P2C3.5.1, P2C3.5.7 | — | NOT_APPLICABLE |
| SI-FSC-022 | Financial Services Cloud · Case Management | PRODUCTISED | OFF-CCM | P2C3.5.1 Case Intake & Classification; P2C3.5.7 Service Process Configuration & Routing | — | MATRIX | SUPPORTED |
| SI-FSC-023 | Financial Services Cloud · Case Management | PRODUCTISED | OFF-CCM | P2C3.5.1 Case Intake & Classification; P2C3.5.7 Service Process Configuration & Routing | — | MATRIX | SUPPORTED |
| SI-FSC-024 | Financial Services Cloud · Case Management | PRODUCTISED | OFF-CCM | P2C3.5.1 Case Intake & Classification; P2C3.5.7 Service Process Configuration & Routing | — | MATRIX | SUPPORTED |
| SI-FSC-025 | Financial Services Cloud · Case Management | PRODUCTISED | OFF-CCM | P2C3.5.1 Case Intake & Classification; P2C3.5.7 Service Process Configuration & Routing | — | MATRIX | SUPPORTED |
| SI-FSC-026 | Financial Services Cloud · Case Management | PRODUCTISED | OFF-CCM | P2C3.5.1 Case Intake & Classification; P2C3.5.7 Service Process Configuration & Routing | — | MATRIX | SUPPORTED |
| SI-FSC-027 | Financial Services Cloud · Case Management | PRODUCTISED | OFF-CCM | P2C3.5.1 Case Intake & Classification; P2C3.5.7 Service Process Configuration & Routing | — | MATRIX | SUPPORTED |
| SI-FSC-028 | Financial Services Cloud · Case Management | PRODUCTISED | OFF-CCM | P2C3.5.1 Case Intake & Classification; P2C3.5.7 Service Process Configuration & Routing | — | MATRIX | SUPPORTED |
| SI-FSC-029 | Financial Services Cloud · Case Management | PRODUCTISED | OFF-CCM | P2C3.5.1 Case Intake & Classification | — | MATRIX | SUPPORTED |
| SI-FSC-030 | Financial Services Cloud · Compliant Data Sharing | ENABLING | — | P1C2.5.4 Data Privacy Governance | P1C2.5.4 | — | NOT_APPLICABLE |
| SI-FSC-031 | Financial Services Cloud · Compliant Data Sharing | ENABLING | — | P1C2.5.4 Data Privacy Governance | P1C2.5.4 | — | NOT_APPLICABLE |
| SI-FSC-032 | Financial Services Cloud · Customization | ENABLING | — | P3C1.5.1 Workflow Design & Orchestration | P3C1.5.1 | — | NOT_APPLICABLE |
| SI-FSC-033 | Financial Services Cloud · Customization | ENABLING | — | P3C1.5.3 Approval Automation | P3C1.5.3 | — | NOT_APPLICABLE |
| SI-FSC-034 | Financial Services Cloud · Customization | ENABLING | — | P3C1.5.1 Workflow Design & Orchestration | P3C1.5.1 | — | NOT_APPLICABLE |
| SI-FSC-035 | Financial Services Cloud · Customization | ENABLING | — | P3C1.5.1 Workflow Design & Orchestration | P3C1.5.1 | — | NOT_APPLICABLE |
| SI-FSC-036 | Financial Services Cloud · Customization | ENABLING | — | P3C1.5.1 Workflow Design & Orchestration | P3C1.5.1 | — | NOT_APPLICABLE |
| SI-FSC-037 | Financial Services Cloud · Customization | ENABLING | — | P3C1.5.1 Workflow Design & Orchestration | P3C1.5.1 | — | NOT_APPLICABLE |
| SI-FSC-038 | Financial Services Cloud · Customization | PRODUCTISED | OFF-FSCP, OFF-DAO | P3C1.5.1 Workflow Design & Orchestration | P3C1.5.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-039 | Financial Services Cloud · Data Processing Engine (DPE) | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-040 | Financial Services Cloud · Data Processing Engine (DPE) | ENABLING | — | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | — | NOT_APPLICABLE |
| SI-FSC-041 | Financial Services Cloud · Document Generation | PRODUCTISED | OFF-DAO, OFF-DLP | P3C1.4.4 Document Generation | P3C1.4.4 | EXCEPTION | UNSUPPORTED |
| SI-FSC-042 | Financial Services Cloud · Document Generation | PRODUCTISED | OFF-DAO, OFF-DLP | P2C2.5.1 E-Signature & Document Execution | — | EXCEPTION | SUPPORTED |
| SI-FSC-043 | Financial Services Cloud · Duplicate Management | ENABLING | — | P3C3.8.4 Data Quality Management | P3C3.8.4 | — | NOT_APPLICABLE |
| SI-FSC-044 | Financial Services Cloud · Duplicate Management | ENABLING | — | P3C3.8.4 Data Quality Management | P3C3.8.4 | — | NOT_APPLICABLE |
| SI-FSC-045 | Financial Services Cloud · Einstein AI | PRODUCTISED | OFF-FSCP | P2C1.4.3 Lead Scoring & Qualification | P2C1.4.3 | EXCEPTION | UNSUPPORTED |
| SI-FSC-046 | Financial Services Cloud · Einstein AI | PRODUCTISED | OFF-FSCP | P2C4.2.1 Next Best Action (NBA) | P2C4.2.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-047 | Financial Services Cloud · Einstein AI | PRODUCTISED | OFF-FSCP | P2C1.6.7 Predictive Analytics | P2C1.6.7 | EXCEPTION | UNSUPPORTED |
| SI-FSC-048 | Financial Services Cloud · Email Integration | ENABLING | — | P2C3.6.6 Employee Experience Enablement | P2C3.6.6 | — | NOT_APPLICABLE |
| SI-FSC-049 | Financial Services Cloud · Email Integration | ENABLING | — | P2C3.6.6 Employee Experience Enablement | P2C3.6.6 | — | NOT_APPLICABLE |
| SI-FSC-050 | Financial Services Cloud · Email Integration | ENABLING | — | P2C3.6.6 Employee Experience Enablement | P2C3.6.6 | — | NOT_APPLICABLE |
| SI-FSC-051 | Financial Services Cloud · Email Integration | ENABLING | — | P2C3.6.6 Employee Experience Enablement | P2C3.6.6 | — | NOT_APPLICABLE |
| SI-FSC-052 | Financial Services Cloud · Email Integration | ENABLING | — | P2C3.6.6 Employee Experience Enablement | P2C3.6.6 | — | NOT_APPLICABLE |
| SI-FSC-053 | Financial Services Cloud · FSC | PRODUCTISED | OFF-DLP | P2C2.2.1 Digital Application Availability | — | MATRIX | SUPPORTED |
| SI-FSC-054 | Financial Services Cloud · FSC | PRODUCTISED | OFF-DLP | P2C2.2.1 Digital Application Availability; P2C2.2.10 Application Flow Screen Configuration | — | MATRIX | SUPPORTED |
| SI-FSC-055 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-056 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-057 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-058 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-059 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-060 | Financial Services Cloud · FSC | ENABLING | — | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | — | NOT_APPLICABLE |
| SI-FSC-061 | Financial Services Cloud · FSC | ENABLING | — | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | — | NOT_APPLICABLE |
| SI-FSC-062 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-063 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-064 | Financial Services Cloud · FSC | GAP | — | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | — | NOT_APPLICABLE |
| SI-FSC-065 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-066 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-067 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-068 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-069 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-070 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-071 | Financial Services Cloud · FSC | GAP | — | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | — | NOT_APPLICABLE |
| SI-FSC-072 | Financial Services Cloud · FSC | GAP | — | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | — | NOT_APPLICABLE |
| SI-FSC-073 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-074 | Financial Services Cloud · FSC | GAP | — | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | — | NOT_APPLICABLE |
| SI-FSC-075 | Financial Services Cloud · FSC | GAP | — | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | — | NOT_APPLICABLE |
| SI-FSC-076 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-077 | Financial Services Cloud · FSC | PRODUCTISED | OFF-DAO | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-078 | Financial Services Cloud · FSC | PRODUCTISED | OFF-DAO | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-079 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-080 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-081 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-082 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-083 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-084 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-085 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-086 | Financial Services Cloud · FSC | PRODUCTISED | OFF-FSCP | P2C3.4.1 Customer Context Visibility (360) | P2C3.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-087 | Financial Services Cloud · Feedback Management | GAP | — | P2C3.2.1 Digital Self-Service Coverage; P2C3.7.1 Feedback Collection | P2C3.2.1, P2C3.7.1 | — | NOT_APPLICABLE |
| SI-FSC-088 | Financial Services Cloud · Feedback Management | GAP | — | P2C2.7.2 Experience Measurement (NPS/CSAT); P2C3.7.1 Feedback Collection | P2C2.7.2, P2C3.7.1 | — | NOT_APPLICABLE |
| SI-FSC-089 | Financial Services Cloud · Feedback Management | GAP | — | P2C2.7.2 Experience Measurement (NPS/CSAT); P2C3.7.1 Feedback Collection | P2C2.7.2, P2C3.7.1 | — | NOT_APPLICABLE |
| SI-FSC-090 | Financial Services Cloud · Feedback Management | GAP | — | P2C2.7.2 Experience Measurement (NPS/CSAT); P2C3.7.1 Feedback Collection | P2C2.7.2, P2C3.7.1 | — | NOT_APPLICABLE |
| SI-FSC-091 | Financial Services Cloud · Feedback Management | GAP | — | P2C2.7.2 Experience Measurement (NPS/CSAT); P2C3.7.1 Feedback Collection | P2C2.7.2, P2C3.7.1 | — | NOT_APPLICABLE |
| SI-FSC-092 | Financial Services Cloud · Feedback Management | GAP | — | P2C2.7.2 Experience Measurement (NPS/CSAT); P2C3.7.1 Feedback Collection | P2C2.7.2, P2C3.7.1 | — | NOT_APPLICABLE |
| SI-FSC-093 | Financial Services Cloud · Feedback Management | GAP | — | P2C2.7.2 Experience Measurement (NPS/CSAT); P2C3.7.1 Feedback Collection | P2C2.7.2, P2C3.7.1 | — | NOT_APPLICABLE |
| SI-FSC-094 | Financial Services Cloud · Feedback Management | GAP | — | P2C2.7.2 Experience Measurement (NPS/CSAT); P2C3.7.1 Feedback Collection | P2C2.7.2, P2C3.7.1 | — | NOT_APPLICABLE |
| SI-FSC-095 | Financial Services Cloud · Feedback Management | GAP | — | P2C2.7.2 Experience Measurement (NPS/CSAT); P2C3.7.1 Feedback Collection | P2C2.7.2, P2C3.7.1 | — | NOT_APPLICABLE |
| SI-FSC-096 | Financial Services Cloud · Feedback Management | GAP | — | P2C2.7.2 Experience Measurement (NPS/CSAT); P2C3.7.1 Feedback Collection | P2C2.7.2, P2C3.7.1 | — | NOT_APPLICABLE |
| SI-FSC-097 | Financial Services Cloud · Feedback Management | GAP | — | P2C2.7.2 Experience Measurement (NPS/CSAT); P2C3.7.1 Feedback Collection | P2C2.7.2, P2C3.7.1 | — | NOT_APPLICABLE |
| SI-FSC-098 | Financial Services Cloud · General | ENABLING | — | P2C3.4.3 Unified Interaction History | P2C3.4.3 | — | NOT_APPLICABLE |
| SI-FSC-099 | Financial Services Cloud · General | ENABLING | — | P2C3.4.3 Unified Interaction History | P2C3.4.3 | — | NOT_APPLICABLE |
| SI-FSC-100 | Financial Services Cloud · General | ENABLING | — | P2C3.4.3 Unified Interaction History | P2C3.4.3 | — | NOT_APPLICABLE |
| SI-FSC-101 | Financial Services Cloud · Leads | PRODUCTISED | OFF-FSCP | P2C1.4.3 Lead Scoring & Qualification; P2C1.4.4 Lead Routing | P2C1.4.3, P2C1.4.4 | EXCEPTION | UNSUPPORTED |
| SI-FSC-102 | Financial Services Cloud · Leads | PRODUCTISED | OFF-FSCP | P2C1.4.3 Lead Scoring & Qualification; P2C1.4.4 Lead Routing | P2C1.4.3, P2C1.4.4 | EXCEPTION | UNSUPPORTED |
| SI-FSC-103 | Financial Services Cloud · Leads | PRODUCTISED | OFF-FSCP | P2C1.4.3 Lead Scoring & Qualification; P2C1.4.4 Lead Routing | P2C1.4.3, P2C1.4.4 | EXCEPTION | UNSUPPORTED |
| SI-FSC-104 | Financial Services Cloud · Leads | PRODUCTISED | OFF-FSCP | P2C1.8.5 Referral Program Management | P2C1.8.5 | EXCEPTION | UNSUPPORTED |
| SI-FSC-105 | Financial Services Cloud · Leads | PRODUCTISED | OFF-FSCP | P2C1.4.1 Lead Capture Forms | P2C1.4.1 | EXCEPTION | UNSUPPORTED |
| SI-FSC-106 | Financial Services Cloud · Omni-Channel | PRODUCTISED | OFF-CCM | P2C3.5.7 Service Process Configuration & Routing | — | MATRIX | SUPPORTED |
| SI-FSC-107 | Financial Services Cloud · Omni-Channel | PRODUCTISED | OFF-CCM | P2C3.5.7 Service Process Configuration & Routing | — | MATRIX | SUPPORTED |
| SI-FSC-108 | Financial Services Cloud · Omni-Channel | PRODUCTISED | OFF-CCM | P2C3.5.7 Service Process Configuration & Routing | — | MATRIX | SUPPORTED |
| SI-FSC-109 | Financial Services Cloud · Omni-Channel | PRODUCTISED | OFF-CCM | P2C3.5.7 Service Process Configuration & Routing | — | MATRIX | SUPPORTED |
| SI-FSC-110 | Financial Services Cloud · Omni-Channel | PRODUCTISED | OFF-CCM | P2C3.5.7 Service Process Configuration & Routing | — | MATRIX | SUPPORTED |
| SI-FSC-111 | Financial Services Cloud · OmniStudio | PRODUCTISED | OFF-DLP, OFF-DAO | P2C2.2.10 Application Flow Screen Configuration | — | EXCEPTION | SUPPORTED |
| SI-FSC-112 | Financial Services Cloud · OmniStudio | ENABLING | — | P2C2.2.10 Application Flow Screen Configuration | P2C2.2.10 | — | NOT_APPLICABLE |
| SI-FSC-113 | Financial Services Cloud · OmniStudio | PRODUCTISED | OFF-FSCP, OFF-DAO | P2C2.2.10 Application Flow Screen Configuration | P2C2.2.10 | EXCEPTION | UNSUPPORTED |
| SI-FSC-114 | Financial Services Cloud · OmniStudio | ENABLING | — | P2C2.2.10 Application Flow Screen Configuration | P2C2.2.10 | — | NOT_APPLICABLE |
| SI-FSC-115 | Financial Services Cloud · OmniStudio | PRODUCTISED | OFF-DAO, OFF-FSCP | P2C2.2.10 Application Flow Screen Configuration | P2C2.2.10 | EXCEPTION | UNSUPPORTED |
| SI-FSC-116 | Financial Services Cloud · OmniStudio | PRODUCTISED | OFF-DAO | P2C2.2.10 Application Flow Screen Configuration | P2C2.2.10 | EXCEPTION | UNSUPPORTED |
| SI-FSC-117 | Financial Services Cloud · OmniStudio | PRODUCTISED | OFF-CCM, OFF-DAO | P2C2.2.10 Application Flow Screen Configuration | P2C2.2.10 | EXCEPTION | UNSUPPORTED |
| SI-FSC-118 | Financial Services Cloud · OmniStudio | ENABLING | — | P2C2.2.10 Application Flow Screen Configuration | P2C2.2.10 | — | NOT_APPLICABLE |
| SI-FSC-119 | Financial Services Cloud · Opportunities | PRODUCTISED | OFF-FSCP | P2C1.4.8 Sales Process & Opportunity Configuration | P2C1.4.8 | EXCEPTION | UNSUPPORTED |
| SI-FSC-120 | Financial Services Cloud · Opportunities | PRODUCTISED | OFF-FSCP | P2C1.4.8 Sales Process & Opportunity Configuration | P2C1.4.8 | EXCEPTION | UNSUPPORTED |
| SI-FSC-121 | Financial Services Cloud · Opportunities | PRODUCTISED | OFF-FSCP | P2C1.4.8 Sales Process & Opportunity Configuration | P2C1.4.8 | EXCEPTION | UNSUPPORTED |
| SI-FSC-122 | Financial Services Cloud · Reports & Dashboards | ENABLING | — | P1C2.8.5 Value Realization Dashboards & Scorecards | P1C2.8.5 | — | NOT_APPLICABLE |
| SI-FSC-123 | Financial Services Cloud · SSO | ENABLING | — | P4C4.2.1 Identity Governance & Administration | P4C4.2.1 | — | NOT_APPLICABLE |
| SI-FSC-124 | Financial Services Cloud · Sales Engagement (High Velocity Sales) | GAP | — | P2C1.4.5 Speed to Lead; P2C1.4.7 Lead Handoff | P2C1.4.5, P2C1.4.7 | — | NOT_APPLICABLE |
| SI-FSC-125 | Financial Services Cloud · Sales Engagement (High Velocity Sales) | GAP | — | P2C1.4.5 Speed to Lead; P2C1.4.7 Lead Handoff | P2C1.4.5, P2C1.4.7 | — | NOT_APPLICABLE |
| SI-FSC-126 | Financial Services Cloud · Sales Engagement (High Velocity Sales) | GAP | — | P2C1.4.5 Speed to Lead; P2C1.4.7 Lead Handoff | P2C1.4.5, P2C1.4.7 | — | NOT_APPLICABLE |
| SI-FSC-127 | Financial Services Cloud · Sales Engagement (High Velocity Sales) | GAP | — | P2C1.4.5 Speed to Lead; P2C1.4.7 Lead Handoff | P2C1.4.5, P2C1.4.7 | — | NOT_APPLICABLE |
| SI-FSC-128 | Financial Services Cloud · Salesforce Org Setup | ENABLING | — | P4C4.2.5 Fine-Grained Entitlement Design | P4C4.2.5 | — | NOT_APPLICABLE |
| SI-FSC-129 | Financial Services Cloud · Salesforce Org Setup | ENABLING | — | P4C4.2.5 Fine-Grained Entitlement Design | P4C4.2.5 | — | NOT_APPLICABLE |
| SI-FSC-130 | Financial Services Cloud · Salesforce Org Setup | ENABLING | — | P4C4.2.5 Fine-Grained Entitlement Design | P4C4.2.5 | — | NOT_APPLICABLE |
| SI-FSC-131 | Financial Services Cloud · Salesforce Org Setup | ENABLING | — | P4C4.2.5 Fine-Grained Entitlement Design | P4C4.2.5 | — | NOT_APPLICABLE |
| SI-FSC-132 | Financial Services Cloud · Shield | GAP | — | P3C3.5.1 Monitoring Program | P3C3.5.1 | — | NOT_APPLICABLE |
| SI-FSC-133 | Financial Services Cloud · Shield | GAP | — | P1C2.6.1 Cyber Governance Framework; P3C3.5.1 Monitoring Program | P1C2.6.1, P3C3.5.1 | — | NOT_APPLICABLE |
| SI-FSC-134 | Financial Services Cloud · Shield | GAP | — | P1C2.6.1 Cyber Governance Framework; P3C3.5.1 Monitoring Program | P1C2.6.1, P3C3.5.1 | — | NOT_APPLICABLE |
| SI-FSC-135 | Financial Services Cloud · Shield | GAP | — | P1C2.6.1 Cyber Governance Framework | P1C2.6.1 | — | NOT_APPLICABLE |
| SI-FSC-136 | Financial Services Cloud · Shield | GAP | — | P1C2.6.1 Cyber Governance Framework | P1C2.6.1 | — | NOT_APPLICABLE |
| SI-FSC-137 | Financial Services Cloud · Timeline & Customer History | PRODUCTISED | OFF-FSCP | P2C3.4.3 Unified Interaction History | P2C3.4.3 | EXCEPTION | UNSUPPORTED |
| SI-FSC-138 | Financial Services Cloud · Timeline & Customer History | PRODUCTISED | OFF-FSCP | P2C3.4.3 Unified Interaction History | P2C3.4.3 | EXCEPTION | UNSUPPORTED |
| SI-MC-001 | Marketing Cloud · MC Engagement | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-MC-002 | Marketing Cloud · MC Engagement | ENABLING | — | P2C1.2.5 Email Marketing; P2C1.5.1 Marketing Automation Platform; P2C4.4.3 Journey Orchestration | P2C1.2.5, P2C1.5.1, P2C4.4.3 | — | NOT_APPLICABLE |
| SI-MC-003 | Marketing Cloud · MC Engagement | PRODUCTISED | OFF-PCE | P2C1.5.1 Marketing Automation Platform; P2C1.5.6 Cross-Channel Orchestration | P2C1.5.1, P2C1.5.6 | EXCEPTION | UNSUPPORTED |
| SI-MC-004 | Marketing Cloud · MC Engagement | ENABLING | — | P2C1.2.5 Email Marketing; P2C1.5.1 Marketing Automation Platform; P2C4.4.3 Journey Orchestration | P2C1.2.5, P2C1.5.1, P2C4.4.3 | — | NOT_APPLICABLE |
| SI-MC-005 | Marketing Cloud · MC Engagement | PRODUCTISED | OFF-PCE | P2C1.2.1 Website Quality; P2C1.4.1 Lead Capture Forms | P2C1.2.1, P2C1.4.1 | EXCEPTION | UNSUPPORTED |
| SI-MC-006 | Marketing Cloud · MC Engagement | PRODUCTISED | OFF-PCE | P2C1.7.2 Consent Management; P2C4.7.3 Preference Management | P2C1.7.2, P2C4.7.3 | EXCEPTION | UNSUPPORTED |
| SI-MC-007 | Marketing Cloud · MC Engagement | PRODUCTISED | OFF-PCE | P2C1.4.6 CRM Integration | P2C1.4.6 | EXCEPTION | UNSUPPORTED |
| SI-MC-008 | Marketing Cloud · MC Engagement | ENABLING | — | P2C1.2.5 Email Marketing; P2C1.5.1 Marketing Automation Platform; P2C4.4.3 Journey Orchestration | P2C1.2.5, P2C1.5.1, P2C4.4.3 | — | NOT_APPLICABLE |
| SI-MC-009 | Marketing Cloud · MC Engagement | ENABLING | — | P2C1.2.5 Email Marketing; P2C1.5.1 Marketing Automation Platform; P2C4.4.3 Journey Orchestration | P2C1.2.5, P2C1.5.1, P2C4.4.3 | — | NOT_APPLICABLE |
| SI-MC-010 | Marketing Cloud · MC Engagement | PRODUCTISED | OFF-PCE | P2C1.2.5 Email Marketing; P2C1.5.1 Marketing Automation Platform; P2C4.4.3 Journey Orchestration | P2C1.2.5, P2C1.5.1 | MATRIX | PARTIAL |
| SI-MC-011 | Marketing Cloud · MC Engagement | PRODUCTISED | OFF-PCE | P2C1.2.5 Email Marketing; P2C1.5.1 Marketing Automation Platform; P2C4.4.3 Journey Orchestration | P2C1.2.5, P2C1.5.1 | MATRIX | PARTIAL |
| SI-MC-012 | Marketing Cloud · MC Engagement | PRODUCTISED | OFF-PCE | P2C1.2.5 Email Marketing; P2C1.5.1 Marketing Automation Platform; P2C4.4.3 Journey Orchestration | P2C1.2.5, P2C1.5.1 | MATRIX | PARTIAL |
| SI-MC-013 | Marketing Cloud · MC Engagement | ENABLING | — | P2C1.2.5 Email Marketing; P2C1.5.1 Marketing Automation Platform; P2C4.4.3 Journey Orchestration | P2C1.2.5, P2C1.5.1, P2C4.4.3 | — | NOT_APPLICABLE |
| SI-MC-014 | Marketing Cloud · MC Engagement | DELIVERY_SERVICE | — | P2C1.2.5 Email Marketing; P2C1.5.1 Marketing Automation Platform; P2C4.4.3 Journey Orchestration | P2C1.2.5, P2C1.5.1, P2C4.4.3 | — | NOT_APPLICABLE |
| SI-MC-015 | Marketing Cloud · MC Engagement | PRODUCTISED | OFF-PCE | P2C4.4.3 Journey Orchestration | — | MATRIX | SUPPORTED |
| SI-MC-016 | Marketing Cloud · MC Engagement | DELIVERY_SERVICE | — | P2C1.2.5 Email Marketing; P2C1.5.1 Marketing Automation Platform; P2C4.4.3 Journey Orchestration | P2C1.2.5, P2C1.5.1, P2C4.4.3 | — | NOT_APPLICABLE |
| SI-MC-017 | Marketing Cloud · MC Engagement | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-MC-018 | Marketing Cloud · MC Engagement | PRODUCTISED | OFF-PCE | P2C1.2.5 Email Marketing; P2C1.5.1 Marketing Automation Platform; P2C4.4.3 Journey Orchestration | P2C1.2.5, P2C1.5.1 | MATRIX | PARTIAL |
| SI-MC-019 | Marketing Cloud · MC Engagement | PRODUCTISED | OFF-PCE | P2C1.2.5 Email Marketing; P2C1.5.1 Marketing Automation Platform; P2C4.4.3 Journey Orchestration | P2C1.2.5, P2C1.5.1 | MATRIX | PARTIAL |
| SI-MC-020 | Marketing Cloud · MC Engagement | PRODUCTISED | OFF-PCE | P2C1.2.5 Email Marketing; P2C1.5.1 Marketing Automation Platform; P2C4.4.3 Journey Orchestration | P2C1.2.5, P2C1.5.1 | MATRIX | PARTIAL |
| SI-MC-021 | Marketing Cloud · MC Engagement | ENABLING | — | P2C1.2.5 Email Marketing; P2C1.5.1 Marketing Automation Platform; P2C4.4.3 Journey Orchestration | P2C1.2.5, P2C1.5.1, P2C4.4.3 | — | NOT_APPLICABLE |
| SI-MC-022 | Marketing Cloud · MC Engagement | ENABLING | — | P2C1.2.5 Email Marketing; P2C1.5.1 Marketing Automation Platform; P2C4.4.3 Journey Orchestration | P2C1.2.5, P2C1.5.1, P2C4.4.3 | — | NOT_APPLICABLE |
| SI-MC-023 | Marketing Cloud · MC Engagement | DELIVERY_SERVICE | — | P2C1.2.5 Email Marketing; P2C1.5.1 Marketing Automation Platform; P2C4.4.3 Journey Orchestration | P2C1.2.5, P2C1.5.1, P2C4.4.3 | — | NOT_APPLICABLE |
| SI-MC-024 | Marketing Cloud · MC Engagement | ENABLING | — | P2C1.2.5 Email Marketing; P2C1.5.1 Marketing Automation Platform; P2C4.4.3 Journey Orchestration | P2C1.2.5, P2C1.5.1, P2C4.4.3 | — | NOT_APPLICABLE |
| SI-MC-025 | Marketing Cloud · MC Engagement | ENABLING | — | P2C1.2.5 Email Marketing; P2C1.5.1 Marketing Automation Platform; P2C4.4.3 Journey Orchestration | P2C1.2.5, P2C1.5.1, P2C4.4.3 | — | NOT_APPLICABLE |
| SI-MC-026 | Marketing Cloud · MC Engagement | ENABLING | — | P2C1.2.5 Email Marketing; P2C1.5.1 Marketing Automation Platform; P2C4.4.3 Journey Orchestration | P2C1.2.5, P2C1.5.1, P2C4.4.3 | — | NOT_APPLICABLE |
| SI-MC-027 | Marketing Cloud · MC Engagement | PRODUCTISED | OFF-PCE | P2C1.2.5 Email Marketing; P2C1.5.1 Marketing Automation Platform; P2C4.4.3 Journey Orchestration | P2C1.2.5, P2C1.5.1 | MATRIX | PARTIAL |
| SI-MC-028 | Marketing Cloud · MC Engagement | PRODUCTISED | OFF-PCE | P2C1.2.5 Email Marketing; P2C1.5.1 Marketing Automation Platform; P2C4.4.3 Journey Orchestration | P2C1.2.5, P2C1.5.1 | MATRIX | PARTIAL |
| SI-MC-029 | Marketing Cloud · MC Intelligence | PRODUCTISED | OFF-PCE | P2C1.6.2 Attribution Modeling; P2C1.6.5 Marketing Dashboards | P2C1.6.2, P2C1.6.5 | EXCEPTION | UNSUPPORTED |
| SI-MC-030 | Marketing Cloud · MC Intelligence | ENABLING | — | P2C1.6.2 Attribution Modeling; P2C1.6.5 Marketing Dashboards | P2C1.6.2, P2C1.6.5 | — | NOT_APPLICABLE |
| SI-MC-031 | Marketing Cloud · MC Intelligence | PRODUCTISED | OFF-PCE | P2C1.6.2 Attribution Modeling; P2C1.6.5 Marketing Dashboards | P2C1.6.2, P2C1.6.5 | EXCEPTION | UNSUPPORTED |
| SI-MC-032 | Marketing Cloud · MC Intelligence | PRODUCTISED | OFF-PCE | P2C1.6.2 Attribution Modeling; P2C1.6.5 Marketing Dashboards | P2C1.6.2, P2C1.6.5 | EXCEPTION | UNSUPPORTED |
| SI-MC-033 | Marketing Cloud · MC Intelligence | PRODUCTISED | OFF-PCE | P2C1.6.2 Attribution Modeling; P2C1.6.5 Marketing Dashboards | P2C1.6.2, P2C1.6.5 | EXCEPTION | UNSUPPORTED |
| SI-MC-034 | Marketing Cloud · MC Intelligence | PRODUCTISED | OFF-PCE | P2C1.6.2 Attribution Modeling; P2C1.6.5 Marketing Dashboards | P2C1.6.2, P2C1.6.5 | EXCEPTION | UNSUPPORTED |
| SI-MC-035 | Marketing Cloud · MC Intelligence | PRODUCTISED | OFF-PCE | P2C1.6.2 Attribution Modeling; P2C1.6.5 Marketing Dashboards | P2C1.6.2, P2C1.6.5 | EXCEPTION | UNSUPPORTED |
| SI-MC-036 | Marketing Cloud · MC Intelligence | PRODUCTISED | OFF-PCE | P2C1.6.2 Attribution Modeling; P2C1.6.5 Marketing Dashboards | P2C1.6.2, P2C1.6.5 | EXCEPTION | UNSUPPORTED |
| SI-MC-037 | Marketing Cloud · MC Intelligence | PRODUCTISED | OFF-PCE | P2C1.6.2 Attribution Modeling; P2C1.6.5 Marketing Dashboards | P2C1.6.2, P2C1.6.5 | EXCEPTION | UNSUPPORTED |
| SI-MC-038 | Marketing Cloud · MC Intelligence | PRODUCTISED | OFF-PCE | P2C1.6.2 Attribution Modeling; P2C1.6.5 Marketing Dashboards | P2C1.6.2, P2C1.6.5 | EXCEPTION | UNSUPPORTED |
| SI-MC-039 | Marketing Cloud · MC Intelligence | PRODUCTISED | OFF-PCE | P2C1.6.2 Attribution Modeling; P2C1.6.5 Marketing Dashboards | P2C1.6.2, P2C1.6.5 | EXCEPTION | UNSUPPORTED |
| SI-MC-040 | Marketing Cloud · MC Intelligence | PRODUCTISED | OFF-PCE | P2C1.6.2 Attribution Modeling; P2C1.6.5 Marketing Dashboards | P2C1.6.2, P2C1.6.5 | EXCEPTION | UNSUPPORTED |
| SI-MC-041 | Marketing Cloud · MC Intelligence | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-MC-042 | Marketing Cloud · MC Personalization | ENABLING | — | P2C4.2.2 Real-Time Decisioning; P2C4.2.3 Contextual Personalization; P2C4.2.7 In-Session Personalization | P2C4.2.2, P2C4.2.3, P2C4.2.7 | — | NOT_APPLICABLE |
| SI-MC-043 | Marketing Cloud · MC Personalization | PRODUCTISED | OFF-PCE | P2C4.2.2 Real-Time Decisioning; P2C4.2.3 Contextual Personalization; P2C4.2.7 In-Session Personalization | P2C4.2.2 | MATRIX | PARTIAL |
| SI-MC-044 | Marketing Cloud · MC Personalization | PRODUCTISED | OFF-PCE | P2C4.2.2 Real-Time Decisioning; P2C4.2.3 Contextual Personalization; P2C4.2.7 In-Session Personalization | P2C4.2.2 | MATRIX | PARTIAL |
| SI-MC-045 | Marketing Cloud · MC Personalization | PRODUCTISED | OFF-PCE | P2C4.2.2 Real-Time Decisioning; P2C4.2.3 Contextual Personalization; P2C4.2.7 In-Session Personalization | P2C4.2.2 | MATRIX | PARTIAL |
| SI-MC-046 | Marketing Cloud · MC Personalization | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-MC-047 | Marketing Cloud · MC Personalization | PRODUCTISED | OFF-PCE | P2C4.2.2 Real-Time Decisioning; P2C4.2.3 Contextual Personalization; P2C4.2.7 In-Session Personalization | P2C4.2.2 | MATRIX | PARTIAL |
| SI-MC-048 | Marketing Cloud · MC Personalization | ENABLING | — | P2C4.2.2 Real-Time Decisioning; P2C4.2.3 Contextual Personalization; P2C4.2.7 In-Session Personalization | P2C4.2.2, P2C4.2.3, P2C4.2.7 | — | NOT_APPLICABLE |
| SI-MC-049 | Marketing Cloud · MC Personalization | PRODUCTISED | OFF-PCE | P2C4.2.2 Real-Time Decisioning; P2C4.2.3 Contextual Personalization; P2C4.2.7 In-Session Personalization | P2C4.2.2 | MATRIX | PARTIAL |
| SI-MC-050 | Marketing Cloud · MC Personalization | PRODUCTISED | OFF-PCE | P2C4.2.2 Real-Time Decisioning; P2C4.2.3 Contextual Personalization; P2C4.2.7 In-Session Personalization | P2C4.2.2 | MATRIX | PARTIAL |
| SI-MC-051 | Marketing Cloud · MC Personalization | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-MC-052 | Marketing Cloud · MC Personalization | PRODUCTISED | OFF-PCE | P2C4.2.2 Real-Time Decisioning; P2C4.2.3 Contextual Personalization; P2C4.2.7 In-Session Personalization | P2C4.2.2 | MATRIX | PARTIAL |
| SI-MC-053 | Marketing Cloud · MC Personalization | PRODUCTISED | OFF-PCE | P2C4.2.2 Real-Time Decisioning; P2C4.2.3 Contextual Personalization; P2C4.2.7 In-Session Personalization | P2C4.2.2 | MATRIX | PARTIAL |
| SI-MC-054 | Marketing Cloud · MC Personalization | PRODUCTISED | OFF-PCE | P2C4.2.2 Real-Time Decisioning; P2C4.2.3 Contextual Personalization; P2C4.2.7 In-Session Personalization | P2C4.2.2 | MATRIX | PARTIAL |
| SI-MC-055 | Marketing Cloud · MC Personalization | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-MC-056 | Marketing Cloud · MC Personalization | PRODUCTISED | OFF-PCE | P2C4.2.2 Real-Time Decisioning; P2C4.2.3 Contextual Personalization; P2C4.2.7 In-Session Personalization | P2C4.2.2 | MATRIX | PARTIAL |
| SI-MCN-001 | Marketing Cloud Next · Agentforce & AI Capabilities | PRODUCTISED | OFF-PCE | P2C1.4.3 Lead Scoring & Qualification; P2C1.5.7 GenAI Content Generation | P2C1.4.3, P2C1.5.7 | EXCEPTION | UNSUPPORTED |
| SI-MCN-002 | Marketing Cloud Next · Agentforce & AI Capabilities | PRODUCTISED | OFF-PCE | P2C1.2.3 Paid Search (SEM); P2C1.6.2 Attribution Modeling | P2C1.2.3, P2C1.6.2 | EXCEPTION | UNSUPPORTED |
| SI-MCN-003 | Marketing Cloud Next · Agentforce & AI Capabilities | PRODUCTISED | OFF-PCE | P2C1.5.7 GenAI Content Generation; P2C1.6.7 Predictive Analytics | P2C1.5.7, P2C1.6.7 | EXCEPTION | UNSUPPORTED |
| SI-MCN-004 | Marketing Cloud Next · Agentforce & AI Capabilities | PRODUCTISED | OFF-PCE | P2C1.5.7 GenAI Content Generation; P2C1.6.7 Predictive Analytics | P2C1.5.7, P2C1.6.7 | EXCEPTION | UNSUPPORTED |
| SI-MCN-005 | Marketing Cloud Next · Analytics & Performance Management | PRODUCTISED | OFF-PCE | P2C1.6.2 Attribution Modeling; P2C1.6.5 Marketing Dashboards | P2C1.6.2, P2C1.6.5 | EXCEPTION | UNSUPPORTED |
| SI-MCN-006 | Marketing Cloud Next · Analytics & Performance Management | PRODUCTISED | OFF-PCE | P2C1.6.2 Attribution Modeling; P2C1.6.5 Marketing Dashboards | P2C1.6.2, P2C1.6.5 | EXCEPTION | UNSUPPORTED |
| SI-MCN-007 | Marketing Cloud Next · Analytics & Performance Management | PRODUCTISED | OFF-PCE | P2C1.6.2 Attribution Modeling; P2C1.6.5 Marketing Dashboards | P2C1.6.2, P2C1.6.5 | EXCEPTION | UNSUPPORTED |
| SI-MCN-008 | Marketing Cloud Next · Campaign Creation & Content | PRODUCTISED | OFF-PCE | P2C1.3.1 Content Strategy; P2C1.5.7 GenAI Content Generation | P2C1.3.1, P2C1.5.7 | EXCEPTION | UNSUPPORTED |
| SI-MCN-009 | Marketing Cloud Next · Campaign Creation & Content | PRODUCTISED | OFF-PCE | P2C1.3.1 Content Strategy; P2C1.5.7 GenAI Content Generation | P2C1.3.1, P2C1.5.7 | EXCEPTION | UNSUPPORTED |
| SI-MCN-010 | Marketing Cloud Next · Campaign Creation & Content | PRODUCTISED | OFF-PCE | P2C1.3.1 Content Strategy; P2C1.5.7 GenAI Content Generation | P2C1.3.1, P2C1.5.7 | EXCEPTION | UNSUPPORTED |
| SI-MCN-011 | Marketing Cloud Next · Channel Setup & Deliverability | PRODUCTISED | OFF-PCE | P2C1.7.2 Consent Management; P2C4.7.3 Preference Management | P2C1.7.2, P2C4.7.3 | EXCEPTION | UNSUPPORTED |
| SI-MCN-012 | Marketing Cloud Next · Channel Setup & Deliverability | ENABLING | — | P2C1.2.5 Email Marketing; P2C1.2.6 SMS & Mobile Marketing | P2C1.2.5, P2C1.2.6 | — | NOT_APPLICABLE |
| SI-MCN-013 | Marketing Cloud Next · Channel Setup & Deliverability | PRODUCTISED | OFF-PCE | P2C1.2.5 Email Marketing; P2C1.2.6 SMS & Mobile Marketing | P2C1.2.5, P2C1.2.6 | EXCEPTION | UNSUPPORTED |
| SI-MCN-014 | Marketing Cloud Next · Channel Setup & Deliverability | PRODUCTISED | OFF-PCE | P2C1.2.5 Email Marketing; P2C1.2.6 SMS & Mobile Marketing | P2C1.2.5, P2C1.2.6 | EXCEPTION | UNSUPPORTED |
| SI-MCN-015 | Marketing Cloud Next · Channel Setup & Deliverability | PRODUCTISED | OFF-PCE | P2C1.2.5 Email Marketing; P2C1.2.6 SMS & Mobile Marketing | P2C1.2.5, P2C1.2.6 | EXCEPTION | UNSUPPORTED |
| SI-MCN-016 | Marketing Cloud Next · Data Foundation & Segmentation | PRODUCTISED | OFF-PCE | P2C1.1.2 Audience Segmentation; P4C1.4.2 Identity Resolution & Unified Customer Profile | — | MATRIX | SUPPORTED |
| SI-MCN-017 | Marketing Cloud Next · Financial Services Specific Configuration | PRODUCTISED | OFF-PCE | P2C1.7.3 Regulatory Compliance (TCPA/CAN-SPAM/CASL); P2C1.7.4 Fair Lending Compliance | P2C1.7.3, P2C1.7.4 | EXCEPTION | UNSUPPORTED |
| SI-MCN-018 | Marketing Cloud Next · Financial Services Specific Configuration | PRODUCTISED | OFF-PCE | P2C1.7.3 Regulatory Compliance (TCPA/CAN-SPAM/CASL); P2C1.7.4 Fair Lending Compliance | P2C1.7.3, P2C1.7.4 | EXCEPTION | UNSUPPORTED |
| SI-MCN-019 | Marketing Cloud Next · Financial Services Specific Configuration | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-MCN-020 | Marketing Cloud Next · Integration & Data Connectivity | PRODUCTISED | OFF-PCE | P2C1.4.6 CRM Integration | P2C1.4.6 | EXCEPTION | UNSUPPORTED |
| SI-MCN-021 | Marketing Cloud Next · Integration & Data Connectivity | PRODUCTISED | OFF-PCE | P2C1.2.3 Paid Search (SEM); P2C1.6.2 Attribution Modeling | P2C1.2.3, P2C1.6.2 | EXCEPTION | UNSUPPORTED |
| SI-MCN-022 | Marketing Cloud Next · Journey Orchestration & Flows | PRODUCTISED | OFF-PCE | P2C1.6.3 A/B Testing | P2C1.6.3 | EXCEPTION | UNSUPPORTED |
| SI-MCN-023 | Marketing Cloud Next · Journey Orchestration & Flows | PRODUCTISED | OFF-PCE | P2C1.5.6 Cross-Channel Orchestration; P2C4.4.3 Journey Orchestration | P2C1.5.6 | MATRIX | PARTIAL |
| SI-MCN-024 | Marketing Cloud Next · Journey Orchestration & Flows | PRODUCTISED | OFF-PCE | P2C1.5.6 Cross-Channel Orchestration; P2C4.4.3 Journey Orchestration | P2C1.5.6 | MATRIX | PARTIAL |
| SI-MCN-025 | Marketing Cloud Next · Journey Orchestration & Flows | PRODUCTISED | OFF-PCE | P2C1.5.6 Cross-Channel Orchestration; P2C4.4.3 Journey Orchestration | P2C1.5.6 | MATRIX | PARTIAL |
| SI-MCN-026 | Marketing Cloud Next · Org Readiness & Licensing | ENABLING | — | P2C1.5.1 Marketing Automation Platform | P2C1.5.1 | — | NOT_APPLICABLE |
| SI-MCN-027 | Marketing Cloud Next · Org Readiness & Licensing | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-MCN-028 | Marketing Cloud Next · Org Readiness & Licensing | ENABLING | — | P2C1.5.1 Marketing Automation Platform | P2C1.5.1 | — | NOT_APPLICABLE |
| SI-MCN-029 | Marketing Cloud Next · Org Readiness & Licensing | ENABLING | — | P2C1.5.1 Marketing Automation Platform | P2C1.5.1 | — | NOT_APPLICABLE |
| SI-MS-001 | MuleSoft · API Design & Governance | PRODUCTISED | OFF-SPOG | P4C3.1.1 EA Framework & Governance; P4C3.3.4 API Lifecycle Management | P4C3.3.4 | MATRIX | PARTIAL |
| SI-MS-002 | MuleSoft · API Design & Governance | PRODUCTISED | OFF-FSCP, OFF-DAO | P4C3.1.1 EA Framework & Governance; P4C3.3.4 API Lifecycle Management | P4C3.1.1, P4C3.3.4 | EXCEPTION | UNSUPPORTED |
| SI-MS-003 | MuleSoft · API Design & Governance | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-MS-004 | MuleSoft · API Design & Governance | ENABLING | — | P4C3.1.1 EA Framework & Governance; P4C3.3.4 API Lifecycle Management | P4C3.1.1, P4C3.3.4 | — | NOT_APPLICABLE |
| SI-MS-005 | MuleSoft · API Development | ENABLING | — | P4C3.3.3 Real-Time API Development | P4C3.3.3 | — | NOT_APPLICABLE |
| SI-MS-006 | MuleSoft · API Development | PRODUCTISED | OFF-FSCP, OFF-DAO | P4C3.3.3 Real-Time API Development | — | EXCEPTION | SUPPORTED |
| SI-MS-007 | MuleSoft · API Development | PRODUCTISED | OFF-FSCP, OFF-DAO, OFF-PCE | P4C3.3.2 Event-Driven Integration | — | EXCEPTION | SUPPORTED |
| SI-MS-008 | MuleSoft · API Development | PRODUCTISED | OFF-FSCP, OFF-DAO | P4C3.3.3 Real-Time API Development | — | EXCEPTION | SUPPORTED |
| SI-MS-009 | MuleSoft · API Development | PRODUCTISED | OFF-FSCP, OFF-DAO | P4C3.3.3 Real-Time API Development | — | EXCEPTION | SUPPORTED |
| SI-MS-010 | MuleSoft · API Development | PRODUCTISED | OFF-FSCP, OFF-DAO, OFF-DMOD | P4C3.3.3 Real-Time API Development | — | EXCEPTION | SUPPORTED |
| SI-MS-011 | MuleSoft · API Management & Security | PRODUCTISED | OFF-AGW | P4C3.3.5 API Security & Gateway Controls | P4C3.3.5 | EXCEPTION | UNSUPPORTED |
| SI-MS-012 | MuleSoft · API Management & Security | ENABLING | — | P4C3.3.5 API Security & Gateway Controls | P4C3.3.5 | — | NOT_APPLICABLE |
| SI-MS-013 | MuleSoft · API Management & Security | ENABLING | — | P4C3.3.5 API Security & Gateway Controls | P4C3.3.5 | — | NOT_APPLICABLE |
| SI-MS-014 | MuleSoft · API Management & Security | ENABLING | — | P4C3.3.5 API Security & Gateway Controls | P4C3.3.5 | — | NOT_APPLICABLE |
| SI-MS-015 | MuleSoft · Accelerators & Prebuilt Assets | PRODUCTISED | OFF-FSCP, OFF-DAO | P4C3.3.1 Enterprise Integration Strategy | — | MATRIX | SUPPORTED |
| SI-MS-016 | MuleSoft · Accelerators & Prebuilt Assets | PRODUCTISED | OFF-FSCP | P4C3.3.1 Enterprise Integration Strategy | — | MATRIX | SUPPORTED |
| SI-MS-017 | MuleSoft · DevOps & Deployment | PRODUCTISED | OFF-SPOG | P4C3.3.4 API Lifecycle Management | P4C3.3.4 | EXCEPTION | UNSUPPORTED |
| SI-MS-018 | MuleSoft · DevOps & Deployment | PRODUCTISED | OFF-SPOG | P4C3.3.4 API Lifecycle Management | P4C3.3.4 | EXCEPTION | UNSUPPORTED |
| SI-MS-019 | MuleSoft · Monitoring & Operations | ENABLING | — | P4C3.3.6 API Analytics & Monitoring | P4C3.3.6 | — | NOT_APPLICABLE |
| SI-MS-020 | MuleSoft · Monitoring & Operations | ENABLING | — | P4C3.3.6 API Analytics & Monitoring | P4C3.3.6 | — | NOT_APPLICABLE |
| SI-MS-021 | MuleSoft · Monitoring & Operations | ENABLING | — | P4C3.3.6 API Analytics & Monitoring | P4C3.3.6 | — | NOT_APPLICABLE |
| SI-MS-022 | MuleSoft · Monitoring & Operations | DELIVERY_SERVICE | — | P4C3.3.6 API Analytics & Monitoring | P4C3.3.6 | — | NOT_APPLICABLE |
| SI-MS-023 | MuleSoft · MuleSoft IDP | PRODUCTISED | OFF-DAO, OFF-DMOD | P3C1.4.1 Document Ingestion; P3C1.4.2 Intelligent Data Extraction | — | EXCEPTION | SUPPORTED |
| SI-MS-024 | MuleSoft · MuleSoft IDP | PRODUCTISED | OFF-DAO, OFF-DMOD | P3C1.4.1 Document Ingestion; P3C1.4.2 Intelligent Data Extraction | — | EXCEPTION | SUPPORTED |
| SI-MS-025 | MuleSoft · MuleSoft IDP | PRODUCTISED | OFF-DAO, OFF-DLP, OFF-DMOD | P3C1.4.1 Document Ingestion; P3C1.4.2 Intelligent Data Extraction | — | EXCEPTION | SUPPORTED |
| SI-MS-026 | MuleSoft · MuleSoft IDP | PRODUCTISED | OFF-DAO, OFF-DMOD | P3C1.4.1 Document Ingestion; P3C1.4.2 Intelligent Data Extraction | — | EXCEPTION | SUPPORTED |
| SI-MS-027 | MuleSoft · Platform Foundation & Setup | ENABLING | — | P4C3.3.5 API Security & Gateway Controls | P4C3.3.5 | — | NOT_APPLICABLE |
| SI-MS-028 | MuleSoft · Platform Foundation & Setup | ENABLING | — | P4C3.3.1 Enterprise Integration Strategy | P4C3.3.1 | — | NOT_APPLICABLE |
| SI-MS-029 | MuleSoft · Platform Foundation & Setup | DELIVERY_SERVICE | — | P4C3.3.1 Enterprise Integration Strategy | P4C3.3.1 | — | NOT_APPLICABLE |
| SI-MS-030 | MuleSoft · Platform Foundation & Setup | ENABLING | — | P4C3.3.1 Enterprise Integration Strategy | P4C3.3.1 | — | NOT_APPLICABLE |
| SI-MS-031 | MuleSoft · Platform Foundation & Setup | ENABLING | — | P4C3.3.1 Enterprise Integration Strategy | P4C3.3.1 | — | NOT_APPLICABLE |
| SI-MS-032 | MuleSoft · Testing & Quality | DELIVERY_SERVICE | — | P4C3.3.4 API Lifecycle Management | P4C3.3.4 | — | NOT_APPLICABLE |
| SI-MS-033 | MuleSoft · Testing & Quality | DELIVERY_SERVICE | — | P4C3.3.4 API Lifecycle Management | P4C3.3.4 | — | NOT_APPLICABLE |
| SI-MS-034 | MuleSoft · Testing & Quality | DELIVERY_SERVICE | — | P4C3.3.4 API Lifecycle Management | P4C3.3.4 | — | NOT_APPLICABLE |
| SI-PERS-001 | Salesforce Personalization · Batch Personalization & Integrations | PRODUCTISED | OFF-PCE | P2C4.2.2 Real-Time Decisioning | P2C4.2.2 | EXCEPTION | UNSUPPORTED |
| SI-PERS-002 | Salesforce Personalization · Batch Personalization & Integrations | PRODUCTISED | OFF-PCE | P2C4.2.2 Real-Time Decisioning | P2C4.2.2 | EXCEPTION | UNSUPPORTED |
| SI-PERS-003 | Salesforce Personalization · Batch Personalization & Integrations | PRODUCTISED | OFF-PCE | P2C4.2.2 Real-Time Decisioning | P2C4.2.2 | EXCEPTION | UNSUPPORTED |
| SI-PERS-004 | Salesforce Personalization · Batch Personalization & Integrations | PRODUCTISED | OFF-PCE | P2C4.2.2 Real-Time Decisioning | P2C4.2.2 | EXCEPTION | UNSUPPORTED |
| SI-PERS-005 | Salesforce Personalization · Data Capturing & SDK Implementation | DELIVERY_SERVICE | — | P2C4.1.2 Behavioral Data Capture | P2C4.1.2 | — | NOT_APPLICABLE |
| SI-PERS-006 | Salesforce Personalization · Data Capturing & SDK Implementation | PRODUCTISED | OFF-PCE | P2C4.1.2 Behavioral Data Capture | P2C4.1.2 | EXCEPTION | UNSUPPORTED |
| SI-PERS-007 | Salesforce Personalization · Data Capturing & SDK Implementation | PRODUCTISED | OFF-PCE | P2C4.1.2 Behavioral Data Capture | P2C4.1.2 | EXCEPTION | UNSUPPORTED |
| SI-PERS-008 | Salesforce Personalization · Data Modeling & Identity Resolution | PRODUCTISED | OFF-PCE | P2C4.2.2 Real-Time Decisioning; P2C4.5.1 Product Propensity Modeling | P2C4.2.2, P2C4.5.1 | EXCEPTION | UNSUPPORTED |
| SI-PERS-009 | Salesforce Personalization · Data Modeling & Identity Resolution | PRODUCTISED | OFF-PCE | P2C4.1.1 Customer Data Foundation (CDP); P4C1.4.2 Identity Resolution & Unified Customer Profile | P2C4.1.1 | MATRIX | PARTIAL |
| SI-PERS-010 | Salesforce Personalization · Data Modeling & Identity Resolution | PRODUCTISED | OFF-PCE | P2C4.1.1 Customer Data Foundation (CDP); P4C1.4.2 Identity Resolution & Unified Customer Profile | P2C4.1.1 | MATRIX | PARTIAL |
| SI-PERS-011 | Salesforce Personalization · Decisioning Engine Configuration | PRODUCTISED | OFF-PCE | P2C4.2.1 Next Best Action (NBA); P2C4.2.2 Real-Time Decisioning | P2C4.2.1, P2C4.2.2 | EXCEPTION | UNSUPPORTED |
| SI-PERS-012 | Salesforce Personalization · Decisioning Engine Configuration | PRODUCTISED | OFF-PCE | P2C4.2.1 Next Best Action (NBA); P2C4.2.2 Real-Time Decisioning | P2C4.2.1, P2C4.2.2 | EXCEPTION | UNSUPPORTED |
| SI-PERS-013 | Salesforce Personalization · Decisioning Engine Configuration | PRODUCTISED | OFF-PCE | P2C4.2.1 Next Best Action (NBA); P2C4.2.2 Real-Time Decisioning | P2C4.2.1, P2C4.2.2 | EXCEPTION | UNSUPPORTED |
| SI-PERS-014 | Salesforce Personalization · Decisioning Engine Configuration | PRODUCTISED | OFF-PCE | P2C4.2.1 Next Best Action (NBA); P2C4.2.2 Real-Time Decisioning | P2C4.2.1, P2C4.2.2 | EXCEPTION | UNSUPPORTED |
| SI-PERS-015 | Salesforce Personalization · Decisioning Engine Configuration | PRODUCTISED | OFF-PCE | P2C4.2.1 Next Best Action (NBA); P2C4.2.2 Real-Time Decisioning | P2C4.2.1, P2C4.2.2 | EXCEPTION | UNSUPPORTED |
| SI-PERS-016 | Salesforce Personalization · Experience Delivery | PRODUCTISED | OFF-PCE | P2C4.2.5 Content Personalization; P2C4.2.7 In-Session Personalization | — | MATRIX | SUPPORTED |
| SI-PERS-017 | Salesforce Personalization · Experience Delivery | PRODUCTISED | OFF-PCE | P2C4.2.5 Content Personalization; P2C4.2.7 In-Session Personalization | — | MATRIX | SUPPORTED |
| SI-PERS-018 | Salesforce Personalization · Experience Delivery | PRODUCTISED | OFF-PCE | P2C4.2.5 Content Personalization; P2C4.2.7 In-Session Personalization | — | MATRIX | SUPPORTED |
| SI-PERS-019 | Salesforce Personalization · Experience Delivery | PRODUCTISED | OFF-PCE | P2C4.2.5 Content Personalization; P2C4.2.7 In-Session Personalization | — | MATRIX | SUPPORTED |
| SI-PERS-020 | Salesforce Personalization · Experimentation & Analytics | PRODUCTISED | OFF-PCE | P2C4.8.1 Personalization Metrics Framework; P2C4.8.3 Experimentation & Testing | — | MATRIX | SUPPORTED |
| SI-PERS-021 | Salesforce Personalization · Experimentation & Analytics | DELIVERY_SERVICE | — | P2C4.8.1 Personalization Metrics Framework | P2C4.8.1 | — | NOT_APPLICABLE |
| SI-PERS-022 | Salesforce Personalization · Experimentation & Analytics | PRODUCTISED | OFF-PCE | P2C4.8.1 Personalization Metrics Framework; P2C4.8.3 Experimentation & Testing | — | MATRIX | SUPPORTED |
| SI-PERS-023 | Salesforce Personalization · Financial Services Specific Configuration | PRODUCTISED | OFF-PCE | P2C4.2.8 Consent-Based Personalization Tiers; P2C4.3.1 Proactive Financial Guidance | P2C4.3.1 | MATRIX | PARTIAL |
| SI-PERS-024 | Salesforce Personalization · Financial Services Specific Configuration | PRODUCTISED | OFF-PCE | P2C4.2.8 Consent-Based Personalization Tiers; P2C4.3.1 Proactive Financial Guidance | P2C4.3.1 | MATRIX | PARTIAL |
| SI-PERS-025 | Salesforce Personalization · Platform Setup & Licensing | DELIVERY_SERVICE | — | — | — | — | NOT_APPLICABLE |
| SI-PERS-026 | Salesforce Personalization · Platform Setup & Licensing | ENABLING | — | P2C4.2.7 In-Session Personalization | P2C4.2.7 | — | NOT_APPLICABLE |
| SI-PERS-027 | Salesforce Personalization · Platform Setup & Licensing | ENABLING | — | P2C4.2.7 In-Session Personalization | P2C4.2.7 | — | NOT_APPLICABLE |
| SI-PERS-028 | Salesforce Personalization · Platform Setup & Licensing | DELIVERY_SERVICE | — | P2C4.2.7 In-Session Personalization | P2C4.2.7 | — | NOT_APPLICABLE |
