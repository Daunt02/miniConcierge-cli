import { Receipt } from './types';

export class ReceiptLedger {
  private receipts: Receipt[] = [];

  add(receipt: Receipt) {
    this.receipts.push(receipt);
  }

  getAll(): Receipt[] {
    return this.receipts;
  }
}
