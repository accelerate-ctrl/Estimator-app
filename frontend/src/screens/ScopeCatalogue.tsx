import { BackLink } from "../components/common";
import CatalogueBrowser from "../components/CatalogueBrowser";

export default function ScopeCatalogue() {
  return (
    <div>
      <BackLink to="/" label="← My estimates" />
      <h1>Scope Catalogue</h1>
      <CatalogueBrowser />
    </div>
  );
}
