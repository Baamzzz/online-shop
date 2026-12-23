// Shared front-end helpers. Every action goes through our own JSON API under /api/v1.

async function api(path, options = {}) {
    const response = await fetch(`/api/v1${path}`, {
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin", // send the HttpOnly login cookie
        ...options,
    });
    const data = response.status === 204 ? null : await response.json().catch(() => null);
    if (!response.ok) {
        throw new Error(errorMessage(data, response.status));
    }
    return data;
}


function errorMessage(data, status) {
    if (data && typeof data.detail === "string") return data.detail;
    if (data && Array.isArray(data.detail)) return data.detail.map((e) => e.msg).join(", ");
    if (status === 401) return "Please log in first";
    if (status === 429) return "Too many attempts, please wait a minute";
    return "Something went wrong, please try again";
}

function showMessage(text, isError = false) {
    const box = document.getElementById("message");
    // textContent (never innerHTML) means server text is shown as text and can't run as code
    box.textContent = text;
    box.className = isError ? "message error" : "message success";
    box.hidden = false;
    box.scrollIntoView({ behavior: "smooth", block: "center"});
}

//any <form data-api="/path"> is sent top that API endpoint as JSON
document.querySelectorAll("form[data-api]").forEach((form) => {
    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const body = Object.fromEntries(new FormData(form));

        // Leave out empty optional fiels, such as a review with no comment
        for (const key of Object.keys(body)) {
            if (body[key] === "") delete body[key];
        }
        // Form values are always text; convert fields markes data-number into numbers
        form.querySelectorAll("[data-number]").forEach((input) => {
            if (input.name in body) body[input.name] = Number(body[input.name]);
        });

        try {
            await api(form.dataset.api, {
                method: form.dataset.method || "POST",
                body: JSON.stringify(body),
            });
            if (form.dataset.redirect) {
                window.location.href = form.dataset.redirect;
            } else {
                showMessage(form.dataset.success || "Done!");
            }
        } catch (error) {
            showMessage(error.message, true);
        }
    });
});

// Any <form data-upload="/path"> sends its file to that API endpoint (multipart, not JSON)
document.querySelectorAll("form[data-upload]").forEach((form) => {
    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        try {
            const response = await fetch(`/api/v1${form.dataset.upload}`, {
                method: "POST",
                body: new FormData(form), // the browser builds the multipart body itself
                credentials: "same-origin",
            });
            const data = await response.json().catch(() => null);
            if (!response.ok) throw new Error(errorMessage(data, response.status));
            window.location.href = form.dataset.redirect || window.location.href;
        } catch (error) {
            showMessage(error.message, true);
        }
    });
});

// Show or hide the Discount and Total rows in the cart table
function showDiscount(label, discount, total) {
  document.getElementById("discount-label").textContent = label;
  document.getElementById("discount-amount").textContent = discount;
  document.getElementById("total-amount").textContent = total;
  document.getElementById("discount-row").hidden = false;
  document.getElementById("total-row").hidden = false;
}

function hideDiscount() {
  document.getElementById("discount-row").hidden = true;
  document.getElementById("total-row").hidden = true;
}

// Promo code box: checks the code and previews the discount, without placing the order
const promoForm = document.querySelector("form[data-promo]");
promoForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const code = promoForm.querySelector("[name=code]").value.trim();
    const result = document.getElementById("promo-result");
    const applied = document.getElementById("applied-promo");

    if (!code) {
        applied.value = "";
        result.hidden = true;
        hideDiscount();
        return;
    }

    try {
        const promo = await api("/promo/validate", {
            method: "POST",
            body: JSON.stringify({ code }),
        });
        // Work in pence to avoid rounding errors. This is only a preview:
        // the server recalculates the real total when the order is placed.
        const subtotalPence = Math.round(Number(promoForm.dataset.subtotal) * 100);
        const discountPence = Math.round((subtotalPence * promo.discount_percent) / 100);
        const pounds = (pence) => (pence / 100).toFixed(2);

        applied.value = promo.code;
        showDiscount(
            `Discount (${promo.code}, ${promo.discount_percent}% off)`,
            `-£${pounds(discountPence)}`,
            `£${pounds(subtotalPence - discountPence)}`
        );
        result.textContent = `${promo.code} applied!`
        result.className = "message success";
    } catch (error) {
        applied.value = ""; // a rejectede code must not be sent with the order
        hideDiscount();
        result.textContent = error.message;
        result.className = "message error";
    }
    result.hidden = false;
});

document.getElementById("logout")?.addEventListener("click", async () => {
    await api("/auth/logout", { method: "POST" });
    window.location.href = "/";
})