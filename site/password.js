// הוספת כפתור עין לכל שדה סיסמה
document.querySelectorAll('input[type="password"]').forEach((input) => {
  const wrapper = document.createElement("div");
  wrapper.style.position = "relative";

  input.before(wrapper);
  wrapper.append(input);

  // משאירים מקום לכפתור בצד ימין של השדה
  input.style.paddingRight = "52px";

  const button = document.createElement("button");
  button.type = "button";
  button.title = "הצגת סיסמה";
  button.setAttribute("aria-label", "הצגת סיסמה");
  button.setAttribute("aria-pressed", "false");
  button.setAttribute("aria-controls", input.id);

  button.style.cssText = `
    position: absolute;
    top: 5px;
    right: 5px;
    width: 40px;
    height: 36px;
    padding: 6px;
    border: 0;
    background: transparent;
    color: #006b50;
    cursor: pointer;
  `;

  // איור עין, ללא תמונה חיצונית
  button.innerHTML = `
    <svg viewBox="0 0 24 24" width="24" height="24"
         fill="none" stroke="currentColor" stroke-width="1.8"
         aria-hidden="true">
      <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/>
      <circle cx="12" cy="12" r="3"/>
      <path class="eye-slash" d="M3 3 21 21" hidden/>
    </svg>
  `;

  button.addEventListener("click", () => {
    const showPassword = input.type === "password";

    input.type = showPassword ? "text" : "password";

    const label = showPassword ? "הסתרת סיסמה" : "הצגת סיסמה";
    button.title = label;
    button.setAttribute("aria-label", label);
    button.setAttribute("aria-pressed", String(showPassword));

    button.querySelector(".eye-slash").style.display =
      showPassword ? "block" : "none";
  });

  button.querySelector(".eye-slash").style.display = "none";
  wrapper.append(button);
});
