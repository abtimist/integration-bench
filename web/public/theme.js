let theme = matchMedia("(prefers-color-scheme: dark)").matches
  ? "dark"
  : "light";
try {
  const saved = localStorage.getItem("bench-theme");
  if (saved === "light" || saved === "dark") theme = saved;
} catch {
  // Use the system preference if local storage is blocked.
}
document.documentElement.dataset.theme = theme;
