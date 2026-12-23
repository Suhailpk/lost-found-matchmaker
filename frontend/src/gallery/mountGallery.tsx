import "../styles/index.css";
import { createRoot } from "react-dom/client";
import { DesignSystemGallery } from "./DesignSystemGallery";

export function mountGallery(rootElement: HTMLElement): void {
  createRoot(rootElement).render(<DesignSystemGallery />);
}
