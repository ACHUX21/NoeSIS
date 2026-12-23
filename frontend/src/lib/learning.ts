/** Keep a mutation's key across a failed request/refresh, but not changed input. */
export class LearningRequestKeys {
  private pending = new Map<string, { fingerprint: string; key: string }>();

  for(operation: string, payload: object): string {
    const fingerprint = JSON.stringify(payload);
    const previous = this.pending.get(operation);
    if (previous?.fingerprint === fingerprint) return previous.key;
    const key = crypto.randomUUID();
    this.pending.set(operation, { fingerprint, key });
    return key;
  }

  complete(operation: string) {
    this.pending.delete(operation);
  }
}
