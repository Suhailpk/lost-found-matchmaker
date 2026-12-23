import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ImagePreview, ImageUpload } from "../src/components/images";

describe("Image privacy, upload bounds & object URL cleanup", () => {
  it("creates transient preview object URLs and revokes them cleanly on replace & unmount", () => {
    const createSpy = vi
      .spyOn(URL, "createObjectURL")
      .mockReturnValueOnce("blob:mock-1")
      .mockReturnValueOnce("blob:mock-2");
    const revokeSpy = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});

    const setLocalStorageSpy = vi.spyOn(Storage.prototype, "setItem");

    const file1 = new File([new Uint8Array([1, 2, 3])], "watch1.jpg", {
      type: "image/jpeg",
    });
    const file2 = new File([new Uint8Array([4, 5, 6])], "watch2.png", {
      type: "image/png",
    });

    const { rerender, unmount } = render(
      <ImagePreview file={file1} alt="Watch photo 1" recognitionFrame />,
    );
    expect(createSpy).toHaveBeenCalledWith(file1);
    expect(screen.getByAltText("Watch photo 1")).toHaveAttribute("src", "blob:mock-1");

    rerender(<ImagePreview file={file2} alt="Watch photo 2" recognitionFrame />);
    expect(revokeSpy).toHaveBeenCalledWith("blob:mock-1");
    expect(createSpy).toHaveBeenCalledWith(file2);

    unmount();
    expect(revokeSpy).toHaveBeenCalledWith("blob:mock-2");
    expect(setLocalStorageSpy).not.toHaveBeenCalled();
  });

  it("falls back cleanly when a remote image fails to load", () => {
    render(
      <ImagePreview src="https://example.invalid/missing.jpg" alt="Missing item photo" />,
    );
    const img = screen.getByAltText("Missing item photo");
    fireEvent.error(img);
    expect(screen.getByText("Image could not be displayed")).toBeInTheDocument();
  });

  it("rejects empty, unsupported MIME, and oversized files while accepting valid JPEG/PNG", () => {
    const onChange = vi.fn();
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:valid");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});

    render(
      <ImageUpload
        label="Reference photo"
        value={null}
        onChange={onChange}
        maxBytes={1024}
      />,
    );

    const fileInput = document.querySelector("input[type='file']") as HTMLInputElement;

    const emptyFile = new File([], "empty.jpg", { type: "image/jpeg" });
    fireEvent.change(fileInput, { target: { files: [emptyFile] } });
    expect(screen.getByRole("alert")).toHaveTextContent(/empty \(0 bytes\)/i);
    expect(onChange).not.toHaveBeenCalled();

    const webpFile = new File([new Uint8Array(64)], "bad.webp", { type: "image/webp" });
    fireEvent.change(fileInput, { target: { files: [webpFile] } });
    expect(screen.getByRole("alert")).toHaveTextContent(/JPEG or PNG/i);
    expect(onChange).not.toHaveBeenCalled();

    const bigFile = new File([new Uint8Array(2048)], "huge.png", { type: "image/png" });
    fireEvent.change(fileInput, { target: { files: [bigFile] } });
    expect(screen.getByRole("alert")).toHaveTextContent(/upload limit/i);
    expect(onChange).not.toHaveBeenCalled();

    const validFile = new File([new Uint8Array(128)], "umbrella.jpg", {
      type: "image/jpeg",
    });
    fireEvent.change(fileInput, { target: { files: [validFile] } });
    expect(onChange).toHaveBeenCalledWith(validFile);
  });
});
