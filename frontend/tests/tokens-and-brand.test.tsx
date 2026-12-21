import { readFileSync } from "node:fs";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { BrandMark } from "../src/components/brand/BrandMark";
import {
  BRAND,
  COLOR_TOKENS,
  IMAGE_QUERY_CONSTRAINTS,
  PAGINATION_DEFAULTS,
  SPACING_SCALE_PX,
} from "../src/tokens/designTokens";

function relativeLuminance(hex: string): number {
  const clean = hex.replace("#", "");
  const [r, g, b] = [0, 2, 4]
    .map((i) => parseInt(clean.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrastRatio(fg: string, bg: string): number {
  const l1 = relativeLuminance(fg);
  const l2 = relativeLuminance(bg);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}

describe("Design tokens & brand mark", () => {
  it("preserves authoritative Stitch palette hex values and spacing scale", () => {
    expect(COLOR_TOKENS.forestInk).toBe("#1D4035");
    expect(COLOR_TOKENS.warmCanvas).toBe("#F5F2E9");
    expect(COLOR_TOKENS.burntTerracotta).toBe("#BA6747");
    expect(COLOR_TOKENS.archiveWhite).toBe("#FFFFFF");
    expect(COLOR_TOKENS.graphite).toBe("#242925");
    expect(SPACING_SCALE_PX).toEqual([4, 8, 12, 16, 24, 32, 48, 64, 96, 128]);
    expect(IMAGE_QUERY_CONSTRAINTS.maxBytes).toBe(8 * 1024 * 1024);
    expect(PAGINATION_DEFAULTS.defaultPageSize).toBe(25);
    expect(PAGINATION_DEFAULTS.maxPageSize).toBe(100);
  });

  it("meets WCAG 2.2 AA contrast thresholds for text and interactive border pairs", () => {
    expect(contrastRatio(COLOR_TOKENS.forestInk, COLOR_TOKENS.archiveWhite)).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(COLOR_TOKENS.graphite, COLOR_TOKENS.warmCanvas)).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(COLOR_TOKENS.tertiary, COLOR_TOKENS.warmCanvas)).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(COLOR_TOKENS.onTerracottaTint, COLOR_TOKENS.terracottaTint)).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(COLOR_TOKENS.error, COLOR_TOKENS.archiveWhite)).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(COLOR_TOKENS.onWarning, COLOR_TOKENS.warning)).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(COLOR_TOKENS.placeholder, COLOR_TOKENS.surfaceLow)).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(COLOR_TOKENS.outline, COLOR_TOKENS.warmCanvas)).toBeGreaterThanOrEqual(3.0);
  });

  it("includes reduced-motion media rules in tokens and base stylesheets", () => {
    const tokensCss = readFileSync("src/styles/tokens.css", "utf-8");
    const baseCss = readFileSync("src/styles/base.css", "utf-8");
    expect(tokensCss).toContain("@media (prefers-reduced-motion: reduce)");
    expect(baseCss).toContain("@media (prefers-reduced-motion: reduce)");
  });

  it("renders BrandMark wordmark, optional tagline, and accessible icon-only mode", () => {
    const { rerender } = render(<BrandMark showTagline />);
    expect(screen.getByText(BRAND.wordmark)).toBeInTheDocument();
    expect(screen.getByText(BRAND.tagline)).toBeInTheDocument();

    rerender(<BrandMark iconOnly />);
    expect(screen.getByRole("img", { name: BRAND.fullName })).toBeInTheDocument();
  });
});
