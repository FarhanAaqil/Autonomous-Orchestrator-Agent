// Resolve only after closing so keyboard focus returns to the initiating control.
export function confirmAction(message:string):Promise<boolean> {
  const previous = document.activeElement;
  const dialog = document.createElement('dialog');
  dialog.className = 'workspace-confirm';
  dialog.setAttribute('aria-label','Confirm action');
  const description = document.createElement('p');
  description.textContent = message;
  dialog.append(description);
  for (const label of ['Cancel','Continue']) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = label;
    button.addEventListener('click',() => dialog.close(label));
    dialog.append(button);
  }
  document.body.append(dialog);
  return new Promise(resolve => {
    dialog.addEventListener('close',() => {
      dialog.remove();
      if (previous instanceof HTMLElement) previous.focus();
      resolve(dialog.returnValue === 'Continue');
    },{once:true});
    dialog.showModal();
  });
}
