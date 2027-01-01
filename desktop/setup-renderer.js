const choices = document.getElementById("choices");
const confirm = document.getElementById("confirm");
const error = document.getElementById("error");

async function select(choice) {
  const buttons = document.querySelectorAll("button");
  buttons.forEach((button) => { button.disabled = true; });
  error.hidden = true;
  try {
    await window.setupBridge.choose(choice);
  } catch (reason) {
    error.textContent = reason instanceof Error ? reason.message : "Setup could not be completed. Please try again.";
    error.hidden = false;
    buttons.forEach((button) => { button.disabled = false; });
  }
}

document.getElementById("upgrade").addEventListener("click", () => select("upgrade"));
document.getElementById("quit").addEventListener("click", () => select("cancel"));
document.getElementById("fresh").addEventListener("click", () => {
  choices.hidden = true;
  confirm.hidden = false;
  document.getElementById("back").focus();
});
document.getElementById("back").addEventListener("click", () => {
  confirm.hidden = true;
  choices.hidden = false;
  document.getElementById("fresh").focus();
});
document.getElementById("start-fresh").addEventListener("click", () => select("fresh"));
