import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { Button, IconButton, LinkButton } from "../src/components/actions";
import {
  Checkbox,
  Input,
  RadioGroup,
  SearchField,
  Select,
  Textarea,
} from "../src/components/forms";
import { Icon } from "../src/components/icons/Icon";

describe("Action primitives", () => {
  it("prevents duplicate clicks when busy or disabled", async () => {
    const user = userEvent.setup();
    const onClick = vi.fn();

    const { rerender } = render(
      <Button variant="primary" busy loadingText="Submitting..." onClick={onClick}>
        Submit
      </Button>,
    );

    const busyBtn = screen.getByRole("button", { name: "Submitting..." });
    expect(busyBtn).toBeDisabled();
    expect(busyBtn).toHaveAttribute("aria-busy", "true");
    await user.click(busyBtn);
    expect(onClick).not.toHaveBeenCalled();

    rerender(
      <Button variant="secondary" disabled onClick={onClick}>
        Disabled
      </Button>,
    );
    await user.click(screen.getByRole("button", { name: "Disabled" }));
    expect(onClick).not.toHaveBeenCalled();

    rerender(
      <Button variant="primary" onClick={onClick}>
        Submit now
      </Button>,
    );
    await user.click(screen.getByRole("button", { name: "Submit now" }));
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it("renders accessible IconButton and LinkButton", () => {
    render(
      <>
        <IconButton ariaLabel="Close drawer" icon={<Icon name="close" />} />
        <LinkButton href="/search" variant="quiet">
          Search archive
        </LinkButton>
      </>,
    );
    expect(screen.getByRole("button", { name: "Close drawer" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Search archive" })).toHaveAttribute(
      "href",
      "/search",
    );
  });
});

describe("Form controls and multilingual support", () => {
  it("associates labels, hints, and accessible errors cleanly", () => {
    render(
      <Input
        label="Item title"
        required
        hint="Use plain distinguishing details."
        error="Item title is required."
      />,
    );

    const input = screen.getByRole("textbox", { name: /Item title/i });
    expect(input).toHaveAttribute("aria-invalid", "true");
    const describedBy = input.getAttribute("aria-describedby") ?? "";
    expect(describedBy).toContain("-hint");
    expect(describedBy).toContain("-error");
    expect(screen.getByRole("alert")).toHaveTextContent("Item title is required.");
  });

  it("handles Malayalam + mixed English text and soft character counts in Textarea", async () => {
    const user = userEvent.setup();
    function Wrapper() {
      const [val, setVal] = useState("കറുത്ത ബാഗ്");
      return (
        <Textarea
          label="Description"
          value={val}
          onChange={(e) => setVal(e.target.value)}
          showCount
          softMaxLength={512}
        />
      );
    }

    render(<Wrapper />);
    const textarea = screen.getByRole("textbox", { name: "Description" });
    expect(textarea).toHaveValue("കറുത്ത ബാഗ്");
    await user.type(textarea, " zip bag");
    expect(textarea).toHaveValue("കറുത്ത ബാഗ് zip bag");
    expect(screen.getByText(/19 \/ 512/)).toBeInTheDocument();
  });

  it("supports keyboard Select, Checkbox, RadioGroup, and SearchField clear/focus", async () => {
    const user = userEvent.setup();
    const onRadio = vi.fn();

    function SearchWrapper() {
      const [q, setQ] = useState("black wallet");
      return <SearchField label="Archive search" value={q} onChange={setQ} />;
    }

    render(
      <>
        <Select
          label="Location"
          defaultValue="library"
          options={[
            { value: "library", label: "Central Library" },
            { value: "courtyard", label: "North Courtyard" },
          ]}
        />
        <Checkbox label="Confirm ownership verification rule" />
        <RadioGroup
          name="lang"
          legend="Language"
          defaultValue="en"
          onChange={onRadio}
          options={[
            { value: "en", label: "English" },
            { value: "ml", label: "മലയാളം" },
          ]}
        />
        <SearchWrapper />
      </>,
    );

    const select = screen.getByRole("combobox", { name: "Location" });
    await user.selectOptions(select, "courtyard");
    expect(select).toHaveValue("courtyard");

    const checkbox = screen.getByRole("checkbox", {
      name: "Confirm ownership verification rule",
    });
    await user.click(checkbox);
    expect(checkbox).toBeChecked();

    await user.click(screen.getByRole("radio", { name: "മലയാളം" }));
    expect(onRadio).toHaveBeenCalledWith("ml");

    const searchInput = screen.getByRole("searchbox", { name: "Archive search" });
    await user.click(screen.getByRole("button", { name: "Clear search query" }));
    expect(searchInput).toHaveValue("");
    expect(searchInput).toHaveFocus();
  });
});
