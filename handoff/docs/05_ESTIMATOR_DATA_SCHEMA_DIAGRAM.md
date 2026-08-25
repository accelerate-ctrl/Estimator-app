# Estimator Data Schema Diagram (Lucid)

## 1. Where the diagram is

The entity relationship diagram is in the Zennify Lucid account: Zennify Estimator, Linkage ERD (simplified, four tables). Edit link: https://lucid.app/lucidchart/707c9311-877b-4fe8-bbb6-1bc609910e1e/edit. View link: https://lucid.app/lucidchart/707c9311-877b-4fe8-bbb6-1bc609910e1e/view.

The full technical entity diagram covering all ten schemas is delivered as `database/ERD.mmd` alongside the Backend Schema document; the Lucid diagram deliberately shows only the four tables that explain the linkage, in one straight chain with no crossing lines.

## 2. The four tables and what each contributes

| Table | Role | Key attributes shown |
|---|---|---|
| Scope Item (GSIM) | The operational master; one row per Scope Item | si_id (primary key); platform_name (L3 level); group_name (L4 level); template_name (the item); description; role; estimating factor; the three tier hours |
| Group to L4 Bridge (reviewed) | The reviewed many-to-many link between a Scope Item Group and catalogue L4 feature rows | platform_name, group_name, l4_key (composite key); mapping status; origin; evidence |
| Catalogue Feature L4 (carries L2, L1, L3) | The catalogue feature row; because it carries its own L2, L3 and derived L1, everything above the bridge is inherited from here | l4_key (primary key); feature name; l3_id (the platform, used as justification); sub_cap_id (L2); sub-capability name; l1_key and name; release |
| Offering to L2 Mapping (Tab 12) | The catalogue's own mapping of offerings to sub-capabilities, the only evidence for offering linkage | offering_id and sub_cap_id (composite key); offering name; rationale; status |

## 3. How to read the chain

1. A Scope Item belongs to one Platform and one Group. The Group, together with its Platform, identifies its bridge rows.
2. Each bridge row points at exactly one catalogue L4 feature row. A Group may have many rows; a feature row may serve many Groups.
3. The feature row carries the L2 sub-capability and the L3 platform. The L2 gives the L1 roll-up; the L3 is the justification and must be one of the platforms bridged to the item's own Platform.
4. The L2 joins to the Offering to L2 Mapping. Every offering mapped to any of the item's L2s is an offering of the item, and an offering spans every item whose L2s it maps: many-to-many in both directions.

Reading the chain from the right answers the Offering filter; reading it from the middle answers the Capability filter; reading only the first table answers the Platform filter. All three return the same Scope Items because they traverse the same rows.

## 4. What the diagram intentionally omits

Platform-to-L3 bridge, item feature links, classifications, offering exceptions, the versioned release tables, the estimate schema and the governance schema. They are described in the Backend Schema document and drawn in the full entity diagram. Omitting them keeps the Lucid diagram readable and accurate to the one idea that matters: the linkage is inherited through the Group's bridge to catalogue feature rows.
