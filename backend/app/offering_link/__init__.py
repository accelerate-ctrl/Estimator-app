"""The direct GSIM -> Productised Offering link (PLAN.md §31.2).

Four small services around migration 0016's tables, each a port of the
mapping contract's reference implementation (handoff/sources/offering_map):

  routing.py   the offering a Scope Item routes to — a call to the database
               function mapping.route_offering(), which is the one
               implementation the validator trigger also runs
  autolink.py  status and capability for a NEW Scope Item, from the approved
               precedent set and the capability texts; run at publication
  resolver.py  one offering decision per estimate line, frozen like the
               line's attribution
  labels.py    the words every screen prints for a decision

The offering always comes from the rule, never from the model; nothing here
writes a row the database trigger would refuse, and every write is audited by
the caller.
"""
