"use strict";

/* Send a form once. A second click while it is submitting does nothing, so a
   double click posts one comment instead of two. */
(() => {
    const forms = document.querySelectorAll("form[data-single-submit]");

    function setBusy(form, busy) {
        form.dataset.submitting = busy ? "true" : "false";
        form.querySelectorAll("button[type='submit']").forEach((button) => {
            button.disabled = busy;
        });
    }

    forms.forEach((form) => {
        form.addEventListener("submit", (event) => {
            if (form.dataset.submitting === "true") {
                event.preventDefault();
                return;
            }
            // Disable after the browser has read the form, so it still submits.
            window.setTimeout(() => setBusy(form, true), 0);
        });
    });

    // Coming back with the Back button restores the page from cache with the
    // button still disabled, so make the forms usable again.
    window.addEventListener("pageshow", (event) => {
        if (event.persisted) {
            forms.forEach((form) => setBusy(form, false));
        }
    });
})();
