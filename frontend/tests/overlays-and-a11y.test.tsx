import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { Button } from "../src/components/actions";
import {
  Breadcrumbs,
  ItemCard,
  Pagination,
  SegmentedControl,
  StatusBadge,
} from "../src/components/content";
import { Alert, NoMatchState } from "../src/components/feedback";
import { Checkbox, Input, SearchField, Select, Textarea } from "../src/components/forms";
import { ConfirmationDialog, Dialog, Drawer, Tooltip } from "../src/components/overlays";

describe("Overlay focus management & accessibility", () => {
  it("traps focus inside Dialog, closes on Escape, and restores trigger focus", async () => {
    const user = userEvent.setup();
    function Wrapper() {
      const [open, setOpen] = useState(false);
      return (
        <div>
          <Button onClick={() => setOpen(true)}>Launch modal</Button>
          <Dialog
            open={open}
            onClose={() => setOpen(false)}
            title="Item custody verification"
            description="Review policy details before proceeding."
            footer={<Button onClick={() => setOpen(false)}>Confirm</Button>}
          >
            <Input label="Notes" />
          </Dialog>
        </div>
      );
    }

    render(<Wrapper />);
    const trigger = screen.getByRole("button", { name: "Launch modal" });
    await user.click(trigger);

    const dialog = screen.getByRole("dialog", { name: "Item custody verification" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    // Initial focus moves inside dialog
    expect(dialog.contains(document.activeElement)).toBe(true);

    // Escape closes and restores focus to trigger button
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("handles ConfirmationDialog confirm callback and Drawer Escape close", async () => {
    const user = userEvent.setup();
    const onConfirm = vi.fn();

    function Wrapper() {
      const [confirmOpen, setConfirmOpen] = useState(false);
      const [drawerOpen, setDrawerOpen] = useState(false);
      return (
        <div>
          <Button onClick={() => setConfirmOpen(true)}>Open Confirm</Button>
          <Button onClick={() => setDrawerOpen(true)}>Open Drawer</Button>
          <ConfirmationDialog
            open={confirmOpen}
            onClose={() => setConfirmOpen(false)}
            onConfirm={onConfirm}
            title="Archive record?"
            description="Confirm action."
            confirmLabel="Yes, archive"
          />
          <Drawer
            open={drawerOpen}
            onClose={() => setDrawerOpen(false)}
            title="Filter details"
          >
            <p>Custody zone filter drawer body.</p>
          </Drawer>
        </div>
      );
    }

    render(<Wrapper />);
    await user.click(screen.getByRole("button", { name: "Open Confirm" }));
    await user.click(screen.getByRole("button", { name: "Yes, archive" }));
    expect(onConfirm).toHaveBeenCalledTimes(1);

    const drawerBtn = screen.getByRole("button", { name: "Open Drawer" });
    await user.click(drawerBtn);
    expect(screen.getByRole("dialog", { name: "Filter details" })).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Filter details" })).not.toBeInTheDocument();
    expect(drawerBtn).toHaveFocus();
  });

  it("shows and hides accessible Tooltip on focus and Escape", async () => {
    const user = userEvent.setup();
    render(
      <Tooltip content="Maximum query size is 8 MiB.">
        <Button>Help</Button>
      </Tooltip>,
    );

    const btn = screen.getByRole("button", { name: "Help" });
    await user.tab();
    expect(btn).toHaveFocus();
    expect(screen.getByRole("tooltip")).toHaveTextContent("Maximum query size is 8 MiB.");

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
  });

  it("passes axe-core WCAG A/AA checks on representative UI compositions", async () => {
    const { container } = render(
      <main>
        <h1>Design system composition check</h1>
        <Breadcrumbs items={[{ label: "Home", href: "/" }, { label: "Search" }]} />
        <SearchField label="Search belonging" value="" onChange={() => {}} />
        <Input label="Color" required hint="e.g. Forest green" />
        <Textarea label="Description" defaultValue="കറുത്ത കുട" showCount softMaxLength={512} />
        <Select
          label="Zone"
          options={[{ value: "all", label: "All zones" }]}
        />
        <Checkbox label="Acknowledge verification notice" />
        <SegmentedControl
          ariaLabel="Mode"
          value="text"
          onChange={() => {}}
          options={[
            { value: "text", label: "Text" },
            { value: "photo", label: "Photo" },
          ]}
        />
        <ItemCard
          referenceCode="ARC-001"
          categoryLabel="Umbrellas"
          title="Pink folding umbrella"
          headingAs="h2"
          description="Compact umbrella in protective sleeve."
          locationLabel="Main Desk"
          statusLabel="In Custody"
          actions={<Button size="sm">Inspect</Button>}
        />
        <StatusBadge label="Verified" tone="success" />
        <Alert tone="info">
          AI returns possible matches only.
        </Alert>
        <NoMatchState />
        <Pagination page={1} totalItems={25} onPageChange={() => {}} />
      </main>,
    );

    const results = await axe.run(container);
    expect(results.violations).toEqual([]);
  });
});
