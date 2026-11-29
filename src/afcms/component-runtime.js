const modules = JSON.parse(document.querySelector("#afcms-component-modules").textContent);

for (const [name, paths] of modules) {
  const imports = await Promise.all(paths.map((path) => import(path)));
  const instances = document.querySelectorAll(`[data-afcms-component="${name}"]`);
  for (const root of instances) {
    const props = JSON.parse(root.dataset.afcmsProps);
    for (const module of imports) module.mount(root, props);
  }
}
