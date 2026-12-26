function total(items, discountPercent = 0) {
  const sum = items.reduce((acc, item) => acc + item.price, 0);
  return Math.round((sum - discountPercent) * 100) / 100;
}

module.exports = { total };
