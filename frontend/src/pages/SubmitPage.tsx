import { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  FileText,
  ImagePlus,
  Upload,
  X,
} from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError, submitPoster, submitText } from "../lib/api";

type InputMode = "text" | "poster";

function today(): string {
  const now = new Date();
  return [
    now.getFullYear(),
    String(now.getMonth() + 1).padStart(2, "0"),
    String(now.getDate()).padStart(2, "0"),
  ].join("-");
}

export function SubmitPage() {
  const navigate = useNavigate();
  const fileInput = useRef<HTMLInputElement>(null);
  const [mode, setMode] = useState<InputMode>("text");
  const [text, setText] = useState("");
  const [sendDate, setSendDate] = useState(today);
  const [file, setFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!file) {
      setPreviewUrl("");
      return;
    }
    const url = URL.createObjectURL(file);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  function chooseFile(nextFile: File | undefined) {
    if (!nextFile) return;
    setError("");
    if (!/\.(jpe?g|png)$/i.test(nextFile.name)) {
      setError("Choose a JPG, JPEG, or PNG poster.");
      return;
    }
    if (nextFile.size > 10 * 1024 * 1024) {
      setError("This image is larger than 10 MB. Choose a smaller poster.");
      return;
    }
    setFile(nextFile);
  }

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    if (!sendDate) {
      setError("Add the date the announcement was originally shared.");
      return;
    }
    if (mode === "text" && !text.trim()) {
      setError("Paste the announcement text before continuing.");
      return;
    }
    if (mode === "poster" && !file) {
      setError("Choose a poster image before continuing.");
      return;
    }

    setBusy(true);
    try {
      const result =
        mode === "text"
          ? await submitText(text.trim(), sendDate)
          : await submitPoster(file!, sendDate);
      navigate(`/review/${encodeURIComponent(result.source_id)}`, {
        state: { submitted: true },
      });
    } catch (cause: unknown) {
      setError(
        cause instanceof ApiError
          ? cause.message
          : "The announcement could not be processed. Your input is still here; try again.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page-wrap submit-page">
      <Link className="back-link" to="/">
        <ArrowLeft aria-hidden="true" size={16} />
        Back to events
      </Link>
      <header className="submit-intro">
        <p className="eyebrow eyebrow--green">CONTRIBUTE TO THE CALENDAR</p>
        <h1>Bring an event into view.</h1>
        <p className="page-deck">
          Share the original announcement. We’ll prepare a draft for someone to review.
        </p>
      </header>

      <div className="submit-layout">
        <form className="submit-form" onSubmit={handleSubmit}>
          <div className="mode-tabs" role="group" aria-label="Announcement format">
            <button
              aria-pressed={mode === "text"}
              className={mode === "text" ? "mode-tab is-active" : "mode-tab"}
              onClick={() => setMode("text")}
              type="button"
            >
              <FileText aria-hidden="true" size={17} />
              Paste text
            </button>
            <button
              aria-pressed={mode === "poster"}
              className={mode === "poster" ? "mode-tab is-active" : "mode-tab"}
              onClick={() => setMode("poster")}
              type="button"
            >
              <ImagePlus aria-hidden="true" size={17} />
              Upload a poster
            </button>
          </div>

          <div className="submit-panel">
            {mode === "text" ? (
              <div className="field-block">
                <div className="field-label-row">
                  <label htmlFor="announcement-text">Original announcement</label>
                  <span>Keep the original wording</span>
                </div>
                <textarea
                  autoComplete="off"
                  id="announcement-text"
                  maxLength={12000}
                  onChange={(event) => setText(event.target.value)}
                  placeholder={"Paste the announcement as it was shared…\n\nInclude the event title and any dates, times, locations, costs or food details that were provided."}
                  required
                  rows={11}
                  value={text}
                />
                <div className="field-foot">
                  <span>Only details in the source will be carried into review.</span>
                  <span>{text.length.toLocaleString()} / 12,000</span>
                </div>
              </div>
            ) : (
              <div className="field-block">
                <span className="field-label">Poster image</span>
                {previewUrl ? (
                  <div className="upload-preview">
                    <img alt={`Preview of ${file?.name}`} src={previewUrl} />
                    <div className="upload-preview__caption">
                      <span>
                        <strong>{file?.name}</strong>
                        <small>{((file?.size ?? 0) / 1024 / 1024).toFixed(2)} MB</small>
                      </span>
                      <button
                        aria-label="Remove selected poster"
                        className="icon-button"
                        onClick={() => {
                          setFile(null);
                          if (fileInput.current) fileInput.current.value = "";
                        }}
                        type="button"
                      >
                        <X aria-hidden="true" size={18} />
                      </button>
                    </div>
                  </div>
                ) : (
                  <label
                    className={`upload-zone${dragging ? " is-dragging" : ""}`}
                    onDragEnter={(event) => {
                      event.preventDefault();
                      setDragging(true);
                    }}
                    onDragLeave={(event) => {
                      event.preventDefault();
                      setDragging(false);
                    }}
                    onDragOver={(event) => event.preventDefault()}
                    onDrop={(event) => {
                      event.preventDefault();
                      setDragging(false);
                      chooseFile(event.dataTransfer.files[0]);
                    }}
                  >
                    <span className="upload-zone__icon">
                      <Upload aria-hidden="true" size={21} />
                    </span>
                    <strong>Drop a poster here, or browse</strong>
                    <span>JPG, JPEG or PNG · up to 10 MB</span>
                    <input
                      accept="image/jpeg,image/png"
                      aria-label="Choose a poster image"
                      className="visually-hidden"
                      onChange={(event) => chooseFile(event.target.files?.[0])}
                      ref={fileInput}
                      type="file"
                    />
                  </label>
                )}
                <p className="field-hint">
                  OCR may miss details on a poster. You’ll be able to check the original
                  image beside every extracted field.
                </p>
              </div>
            )}

            <div className="field-block send-date-field">
              <label htmlFor="send-date">When was this announcement shared?</label>
              <input
                id="send-date"
                max={today()}
                onChange={(event) => setSendDate(event.target.value)}
                required
                type="date"
                value={sendDate}
              />
              <span className="field-hint">
                This helps interpret relative dates like “next Friday.”
              </span>
            </div>

            {error && (
              <div className="inline-alert inline-alert--error" role="alert">
                <span>{error}</span>
              </div>
            )}

            <div className="submit-actions">
              <span className="submit-assurance">
                Nothing is published without a human check.
              </span>
              <button
                className="button button--primary button--large"
                disabled={busy}
                type="submit"
              >
                {busy ? (
                  <>
                    <span className="button-spinner" aria-hidden="true" />
                    Preparing review…
                  </>
                ) : (
                  <>
                    Continue to review <ArrowRight aria-hidden="true" size={17} />
                  </>
                )}
              </button>
            </div>
            {busy && (
              <p aria-live="polite" className="processing-note" role="status">
                Running the local extraction pipeline. This can take a moment.
              </p>
            )}
          </div>
        </form>

        <aside className="submit-aside">
          <span className="eyebrow">WHAT HAPPENS NEXT</span>
          <ol className="process-steps">
            <li>
              <span>01</span>
              <div>
                <strong>Source stays attached</strong>
                <p>Your text or poster remains available beside the draft.</p>
              </div>
            </li>
            <li>
              <span>02</span>
              <div>
                <strong>Details are prepared locally</strong>
                <p>Gemma and Tesseract run on this machine, not a cloud AI service.</p>
              </div>
            </li>
            <li>
              <span>03</span>
              <div>
                <strong>A person checks the draft</strong>
                <p>Missing or uncertain details are highlighted before anything is saved.</p>
              </div>
            </li>
          </ol>
          <Link className="aside-secondary-link" to="/review">
            Go to review queue <ArrowRight aria-hidden="true" size={15} />
          </Link>
        </aside>
      </div>
    </div>
  );
}
