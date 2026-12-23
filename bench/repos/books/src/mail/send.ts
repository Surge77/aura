export type Mail = { to: string; subject: string; text: string };

export const outbox: Mail[] = [];

export function send(mail: Mail): void {
  outbox.push(mail);
}
