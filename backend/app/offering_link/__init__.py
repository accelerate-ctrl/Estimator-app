"""The GSIM -> Productised Offering link, in schema `offering` (PLAN.md §33).

Six small services around migrations 0015 + 0016, each a port of the mapping
contract's reference implementation (handoff/sources/offering_map, v5.5):

  routing.py    the offering a Scope Item routes to — a call to the database
                function offering.route_offering(), which is the one
                implementation the validator trigger also runs
  services.py   delivery-service detection, the platform registry and the
                companion rules — offering.detect_service(), platform_in_stack(),
                propose_companions()
  autolink.py   status, offering, data-product offering and capability for a
                NEW Scope Item, from the approved precedent set and the target
                texts; run at publication
  resolver.py   one offering decision per estimate line, frozen like the
                line's attribution
  labels.py     the words every screen prints for a decision
  integrity.py  the two relationship views every write path checks afterwards

The offering always comes from the rule, never from the model. The decision
row (offering.scope_item_mapping) is what a person approves; the database keeps
the primary link row in step with it. Nothing here writes outside schema
offering, and every write is audited by the caller.
"""
