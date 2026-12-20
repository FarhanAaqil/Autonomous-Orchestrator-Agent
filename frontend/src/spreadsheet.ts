export function spreadsheetCell(value: string) {
  const flat = value.replace(/[\t\r\n]+/g,' ');
  return /^\s*[=+@-]/.test(flat) && !/^-\d+(\.\d+)?$/.test(flat) ? "'" + flat : flat;
}
