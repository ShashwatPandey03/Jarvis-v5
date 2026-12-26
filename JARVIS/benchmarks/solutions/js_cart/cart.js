function total(items, discountPercent = 0) {
  const sum = items.reduce((acc, item) => acc + item.price * item.qty, 0);
  return Math.round(sum * (1 - discountPercent / 100) * 100) / 100;
}

module.exports = { total };
