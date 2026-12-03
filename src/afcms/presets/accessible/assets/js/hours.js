for (const schedule of document.querySelectorAll('[data-hours]')) {
  const { days, open, close, zone } = schedule.dataset;
  const format = new Intl.DateTimeFormat('en-GB', {
    timeZone: zone, weekday: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  });
  function update() {
    const parts = Object.fromEntries(format.formatToParts(new Date()).map(part => [part.type, part.value]));
    const day = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].indexOf(parts.weekday) + 1;
    const time = parts.hour + ':' + parts.minute;
    const available = days.split(',').includes(String(day)) && open <= time && time < close;
    schedule.querySelector('[data-open-status]').textContent = available ? 'Сейчас открыто.' : 'Сейчас закрыто.';
  }
  update();
  setInterval(update, 60000);
}
