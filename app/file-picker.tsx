"use client";

import { useEffect, useId, useRef, useState } from "react";
import { Icon } from "./icons";

type FilePickerProps = {
  title: string;
  accept: string;
  formats: string;
  files: readonly File[];
  onFiles: (files: File[]) => void;
  hint?: string;
  listLabel?: string;
  multiple?: boolean;
  required?: boolean;
  maxBytes: number;
  maxFiles?: number;
  maxTotalBytes?: number;
  disabled?: boolean;
  processing?: string;
};

export const financialFileBytes = 5_000_000;

function limitText(bytes: number) {
  return bytes % 1_000_000 === 0 ? `${bytes / 1_000_000} MB` : `${Math.floor(bytes / 1024 ** 2)} MiB`;
}

function fileSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KiB`;
  return `${(bytes / 1024 ** 2).toFixed(1)} MiB`;
}

function identity(file: File) {
  return JSON.stringify([file.name, file.size, file.lastModified]);
}

export function FilePicker({
  title, accept, formats, files, onFiles, hint, listLabel = "Selected files", multiple = false, required = false,
  maxBytes, maxFiles, maxTotalBytes, disabled, processing,
}: FilePickerProps) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const choose = useRef<HTMLButtonElement>(null);
  const restoreFocus = useRef(false);
  const depth = useRef(0);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState("");
  const locked = disabled || !!processing;

  useEffect(() => {
    if (locked || !restoreFocus.current) return;
    if (document.activeElement === document.body) choose.current?.focus();
    restoreFocus.current = false;
  }, [locked, files.length]);

  function select(additions: File[]) {
    if (locked || !additions.length) return;
    const types = accept.toLowerCase().split(",").map(type => type.trim());
    const invalid = additions.find(file => !file.size || file.size > maxBytes || !types.some(type =>
      type.startsWith(".") ? file.name.toLowerCase().endsWith(type) : file.type.toLowerCase() === type));
    if (invalid) {
      setError(`${invalid.name} must be a non-empty ${formats} file no larger than ${limitText(maxBytes)}.`);
      return;
    }
    if (!multiple && additions.length !== 1) {
      setError("Select one file at a time.");
      return;
    }
    const selected = new Map(files.map(file => [identity(file), file]));
    for (const file of additions) {
      const key = identity(file);
      if (!selected.has(key)) selected.set(key, file);
    }
    const next = multiple ? [...selected.values()] : additions;
    if (maxFiles && next.length > maxFiles) {
      setError(`Select up to ${maxFiles} files.`);
      return;
    }
    if (maxTotalBytes && next.reduce((sum, file) => sum + file.size, 0) > maxTotalBytes) {
      setError(`Keep the combined size to ${limitText(maxTotalBytes)} or less.`);
      return;
    }
    setError("");
    if (!multiple || next.length !== files.length) onFiles(next);
  }

  return <section className={"file-picker" + (dragging && !locked ? " is-dragging" : "")}
    aria-labelledby={id + "-title"}
    onDragEnter={event => {
      if (!event.dataTransfer.types.includes("Files")) return;
      event.preventDefault();
      depth.current++;
      if (!locked) setDragging(true);
    }}
    onDragOver={event => {
      if (!event.dataTransfer.types.includes("Files")) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = locked ? "none" : "copy";
    }}
    onDragLeave={() => {
      depth.current = Math.max(0, depth.current - 1);
      if (!depth.current) setDragging(false);
    }}
    onDrop={event => {
      if (!event.dataTransfer.types.includes("Files")) return;
      event.preventDefault();
      depth.current = 0;
      setDragging(false);
      select(Array.from(event.dataTransfer.files));
    }}>
    <div className="file-picker-top">
      <span className="file-picker-icon"><Icon name="upload" size={22}/></span>
      <div className="file-picker-copy">
        <div className="file-picker-label"><strong id={id + "-title"}>{title}</strong> <span>{required ? "Required" : "Optional"}</span></div>
        <p id={id + "-hint"}>Drop {multiple ? "" : "a "}{formats} {multiple ? "files" : "file"} here or browse. Up to {limitText(maxBytes)} per file.
          {maxFiles && maxTotalBytes ? ` Up to ${maxFiles} files and ${limitText(maxTotalBytes)} total.` : ""}{hint && <> {hint}</>}</p>
      </div>
      <input ref={input} type="file" hidden multiple={multiple} accept={accept} disabled={locked} aria-label={title}
        onChange={event => {
          const additions = Array.from(event.currentTarget.files ?? []);
          event.currentTarget.value = "";
          select(additions);
        }}/>
      <button ref={choose} type="button" className="button primary file-picker-choose" disabled={locked}
        aria-describedby={id + "-hint"} onClick={() => input.current?.click()}>
        {multiple ? "Choose Files" : files.length ? "Replace File" : "Choose File"}
      </button>
    </div>
    {(processing || files.length > 0) && <p className="file-picker-status" role="status">
      {processing || `${files.length} ${files.length === 1 ? "file" : "files"} selected`}
    </p>}
    {!!files.length && <ul className="file-picker-list" aria-label={listLabel}>
      {files.map((file, index) => <li key={identity(file)}>
        <div><strong>{file.name}</strong><small>{file.name.split(".").pop()?.toUpperCase()} · {fileSize(file.size)}</small></div>
        <button type="button" className="button outline" disabled={locked} aria-label={`Remove ${file.name}`}
          onClick={() => {
            restoreFocus.current = true;
            setError("");
            onFiles(files.filter((_, position) => index !== position));
          }}>Remove</button>
      </li>)}
    </ul>}
    {error && <p className="form-error" role="alert">{error}</p>}
  </section>;
}
