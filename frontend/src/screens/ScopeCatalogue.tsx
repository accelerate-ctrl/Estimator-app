import { Breadcrumbs } from "../App";
import CatalogueBrowser from "../components/CatalogueBrowser";

/** The shared library on its own: the same card and the same pane as the
 * workspace, with nothing to add to (PLAN.md §47). */
export default function ScopeCatalogue() {
  return (
    <div>
      <Breadcrumbs trail={[{ label: "Scope catalogue" }]} />
      <h1>Scope catalogue</h1>
      <p className="lede">
        The shared library, by Platform, Capability or Offering. Open an estimate to add any of it.
      </p>
      <CatalogueBrowser />
    </div>
  );
}
