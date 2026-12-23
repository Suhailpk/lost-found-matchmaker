import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { Button } from "../src/components/actions";
import {
  Breadcrumbs,
  DataTable,
  ItemCard,
  Pagination,
  SegmentedControl,
  StatusBadge,
} from "../src/components/content";
import {
  Alert,
  ErrorBanner,
  LoadingSpinner,
  NoMatchState,
  ToastRegion,
} from "../src/components/feedback";

describe("Content & navigation components", () => {
  it("renders ItemCard without AI similarity percentages and renders Malayalam titles", () => {
    render(
      <ItemCard
        referenceCode="ARC-0418"
        categoryLabel="Wallets"
        title="കറുത്ത വാലറ്റ് (Black bifold wallet)"
        description="Worn leather wallet recovered near library."
        locationLabel="Central Library • Logged in custody"
        statusLabel="In Custody"
        statusTone="sage"
      />,
    );

    expect(screen.getByText("ARC-0418")).toBeInTheDocument();
    expect(screen.getByText("In Custody")).toBeInTheDocument();
    expect(screen.getByText(/കറുത്ത വാലറ്റ്/)).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/%/);
  });

  it("renders semantic DataTable with caption, scope=col headers, and responsive mobile rows", () => {
    render(
      <DataTable
        caption="Found items"
        rows={[
          { id: "1", ref: "ARC-101", title: "Blue Umbrella", status: "In Custody" },
        ]}
        getRowKey={(r) => r.id}
        columns={[
          { key: "ref", header: "Reference", renderCell: (r) => r.ref },
          { key: "title", header: "Item", renderCell: (r) => r.title },
          {
            key: "status",
            header: "Status",
            renderCell: (r) => <StatusBadge label={r.status} tone="sage" />,
          },
        ]}
        getMobileTitle={(r) => r.title}
        getMobileActions={() => <Button size="sm">Inspect</Button>}
      />,
    );

    const headers = screen.getAllByRole("columnheader");
    expect(headers).toHaveLength(3);
    headers.forEach((th) => expect(th).toHaveAttribute("scope", "col"));
    expect(screen.getByRole("button", { name: "Inspect" })).toBeInTheDocument();
  });

  it("renders accurate Pagination boundaries and handles page & page-size updates", async () => {
    const user = userEvent.setup();
    const onPageChange = vi.fn();
    const onPageSizeChange = vi.fn();

    render(
      <Pagination
        page={1}
        pageSize={25}
        totalItems={60}
        onPageChange={onPageChange}
        onPageSizeChange={onPageSizeChange}
      />,
    );

    expect(screen.getByText("Showing 1–25 of 60 entries")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous page" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Page 2" }));
    expect(onPageChange).toHaveBeenCalledWith(2);

    await user.selectOptions(screen.getByLabelText("Items per page"), "100");
    expect(onPageSizeChange).toHaveBeenCalledWith(100);
  });

  it("navigates SegmentedControl via keyboard arrow keys", async () => {
    const user = userEvent.setup();
    function Wrapper() {
      const [mode, setMode] = useState("text");
      return (
        <SegmentedControl
          ariaLabel="Search modes"
          mode="tablist"
          value={mode}
          onChange={setMode}
          options={[
            { value: "text", label: "Text" },
            { value: "photo", label: "Photo" },
            { value: "combined", label: "Combined" },
          ]}
        />
      );
    }

    render(<Wrapper />);
    const textTab = screen.getByRole("tab", { name: "Text" });
    textTab.focus();
    await user.keyboard("{ArrowRight}");
    const photoTab = screen.getByRole("tab", { name: "Photo" });
    expect(photoTab).toHaveAttribute("aria-selected", "true");
    expect(photoTab).toHaveFocus();
  });

  it("renders Breadcrumbs and exact No close match. state copy", () => {
    render(
      <>
        <Breadcrumbs
          items={[{ label: "Home", href: "/" }, { label: "Results" }]}
        />
        <NoMatchState />
      </>,
    );
    expect(screen.getByText("Results")).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("heading", { name: "No close match." })).toBeInTheDocument();
  });
});

describe("Feedback primitives", () => {
  it("renders accessible Alert, ErrorBanner retry, Toast dismiss, and indeterminate LoadingSpinner", async () => {
    const user = userEvent.setup();
    const onRetry = vi.fn();
    const onDismiss = vi.fn();

    render(
      <>
        <Alert tone="warning" title="Verification needed">
          Staff check required.
        </Alert>
        <ErrorBanner message="Network timeout." onRetry={onRetry} />
        <ToastRegion
          toasts={[{ id: "t1", tone: "success", title: "Saved" }]}
          onDismiss={onDismiss}
        />
        <LoadingSpinner label="Searching..." />
      </>,
    );

    const spinner = screen.getByText("Searching...").closest("[role='status']");
    expect(spinner).toHaveAttribute("aria-busy", "true");
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
    await user.click(screen.getByRole("button", { name: "Dismiss Saved" }));
    expect(onDismiss).toHaveBeenCalledWith("t1");
  });
});
