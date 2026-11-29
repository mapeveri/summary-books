const reader = document.querySelector("#book-reader");
const fullBook = document.querySelector("#full-book");
const preview = document.querySelector("#cited-page");
const pageLink = document.querySelector("#cited-page-link");
const pageImage = document.querySelector("#cited-page-image");
const pageError = document.querySelector("#cited-page-error");

pageImage.addEventListener("error", () => {
  pageError.hidden = false;
});

document.addEventListener("click", (event) => {
  const citation = event.target.closest("a[data-preview]");
  if (!citation || event.defaultPrevented || event.button !== 0 ||
      event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) {
    return;
  }

  event.preventDefault();
  const label = citation.textContent.trim();
  pageLink.href = citation.href;
  pageLink.textContent = label;
  pageImage.alt = label;
  pageError.hidden = true;
  pageImage.src = citation.dataset.preview;
  fullBook.hidden = true;
  preview.hidden = false;
  if (window.matchMedia("(max-width: 760px)").matches) {
    reader.scrollIntoView({ block: "start" });
  }
});

document.addEventListener("submit", async (event) => {
  if (event.target.id !== "overview-form") {
    return;
  }

  event.preventDefault();
  const form = event.target;
  const button = form.querySelector("button");
  const status = document.querySelector("#overview-status");
  button.disabled = true;
  status.hidden = false;
  status.textContent = "Writing and reviewing the guide against the PDF. This can take several minutes…";

  try {
    const response = await fetch(form.action, { method: "POST", body: new FormData(form) });
    if (!response.ok) {
      throw new Error("Overview request failed");
    }
    const page = new DOMParser().parseFromString(await response.text(), "text/html");
    const overview = page.querySelector("#overview");
    if (!overview) {
      throw new Error("Overview section missing");
    }
    document.querySelector("#overview").replaceWith(overview);
  } catch {
    status.textContent = "The overview request failed. Reload the book to check whether it was saved, then try again.";
    button.disabled = false;
  }
});
