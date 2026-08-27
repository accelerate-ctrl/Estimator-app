import { Breadcrumbs } from "../App";
import CatalogueBrowser from "../components/CatalogueBrowser";

export default function ScopeCatalogue() {
  return (
    <div>
      <Breadcrumbs trail={[{ label: "Scope catalogue" }]} />
      <h1>Scope Catalogue</h1>
      <p className="lede">
        The whole shared library, on the three rails the database supports: by Platform, by Capability, and by
        Offering. Open an estimate to add anything from here to it.
      </p>
      <CatalogueBrowser />
    </div>
  );
}
