import { useRef, type KeyboardEvent, type ReactNode } from "react";
import styles from "./Content.module.css";

export interface SegmentedOption<T extends string = string> {
  value: T;
  label: string;
  icon?: ReactNode;
  disabled?: boolean;
}

export interface SegmentedControlProps<T extends string = string> {
  ariaLabel: string;
  options: SegmentedOption<T>[];
  value: T;
  onChange: (value: T) => void;
  mode?: "radiogroup" | "tablist";
  className?: string;
}

export function SegmentedControl<T extends string = string>({
  ariaLabel,
  options,
  value,
  onChange,
  mode = "radiogroup",
  className,
}: SegmentedControlProps<T>) {
  const buttonRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const itemRole = mode === "tablist" ? "tab" : "radio";

  function moveSelection(startIndex: number, step: number) {
    if (options.length === 0) return;
    let idx = startIndex;
    for (let i = 0; i < options.length; i += 1) {
      idx = (idx + step + options.length) % options.length;
      if (!options[idx]?.disabled) {
        onChange(options[idx].value);
        buttonRefs.current[idx]?.focus();
        return;
      }
    }
  }

  function handleKeyDown(index: number, event: KeyboardEvent<HTMLButtonElement>) {
    switch (event.key) {
      case "ArrowRight":
      case "ArrowDown":
        event.preventDefault();
        moveSelection(index, 1);
        break;
      case "ArrowLeft":
      case "ArrowUp":
        event.preventDefault();
        moveSelection(index, -1);
        break;
      case "Home": {
        event.preventDefault();
        const firstEnabled = options.findIndex((o) => !o.disabled);
        if (firstEnabled >= 0) {
          onChange(options[firstEnabled].value);
          buttonRefs.current[firstEnabled]?.focus();
        }
        break;
      }
      case "End": {
        event.preventDefault();
        const lastIdx = [...options].reverse().findIndex((o) => !o.disabled);
        if (lastIdx >= 0) {
          const realIdx = options.length - 1 - lastIdx;
          onChange(options[realIdx].value);
          buttonRefs.current[realIdx]?.focus();
        }
        break;
      }
    }
  }

  return (
    <div
      role={mode}
      aria-label={ariaLabel}
      className={[styles.segmentedTrack, className ?? ""].filter(Boolean).join(" ")}
    >
      {options.map((option, index) => {
        const isSelected = option.value === value;
        return (
          <button
            key={option.value}
            ref={(el) => {
              buttonRefs.current[index] = el;
            }}
            type="button"
            role={itemRole}
            aria-checked={itemRole === "radio" ? isSelected : undefined}
            aria-selected={itemRole === "tab" ? isSelected : undefined}
            tabIndex={isSelected ? 0 : -1}
            disabled={option.disabled}
            onClick={() => onChange(option.value)}
            onKeyDown={(e) => handleKeyDown(index, e)}
            className={[
              styles.segmentedButton,
              isSelected ? styles.segmentedButtonActive : "",
            ]
              .filter(Boolean)
              .join(" ")}
          >
            {option.icon}
            <span>{option.label}</span>
          </button>
        );
      })}
    </div>
  );
}
