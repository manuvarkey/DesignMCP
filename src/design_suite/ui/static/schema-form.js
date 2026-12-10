// Render schema-backed fields while leaving omitted values for the Python model to default.
export function node(tag, {className = "", text = ""} = {}) {
  const element = document.createElement(tag);
  element.className = className;
  element.textContent = text;
  return element;
}

export function action(text, handler) {
  const button = node("button", {className: "small-button", text});
  button.type = "button";
  button.addEventListener("click", handler);
  return button;
}

export function isRecord(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

export function fieldName(key) {
  return key.replace(/_/g, " ").replace(/^./, letter => letter.toUpperCase()).replace(/\bups\b/gi, "UPS");
}

function pathFor(element, path) {
  element.dataset.path = JSON.stringify(path);
}

function withProperty(record, key, value) {
  const next = {...record};
  delete next[key];
  if (value !== undefined) {
    return {...next, [key]: value};
  }
  return next;
}

function option(value, label) {
  const item = node("option", {text: label});
  item.value = value;
  return item;
}

export function createSchemaForm(root, getInputs, setInputs) {
  let nextId = 0;

  function resolve(schema) {
    if (schema.$ref?.startsWith("#/")) {
      const target = schema.$ref.slice(2).split("/").reduce(
        (value, key) => value?.[key.replace(/~1/g, "/").replace(/~0/g, "~")],
        root,
      );
      if (target) {
        const {$ref, ...local} = schema;
        return {...target, ...local};
      }
    }
    return schema;
  }

  function describe(raw) {
    const schema = resolve(raw);
    const branches = schema.anyOf ?? schema.oneOf ?? [];
    const nonNull = branches.filter(branch => branch.type !== "null");
    if (branches.length > 1 && nonNull.length === 1) {
      const {anyOf, oneOf, ...local} = schema;
      return {...resolve(nonNull[0]), ...local, nullable: true};
    }
    return schema;
  }

  function quantity(schema) {
    const keys = Object.keys(schema.properties ?? {});
    return schema.type === "object" && keys.length === 2
      && schema.required?.includes("value") && schema.required?.includes("unit")
      && schema.properties.value?.type === "number" && schema.properties.unit?.type === "string";
  }

  function collection(schema) {
    return (schema.type === "object" && !quantity(schema)) || schema.type === "array";
  }

  function seed(schema) {
    const spec = describe(schema);
    if (Array.isArray(spec.default) || isRecord(spec.default)) return structuredClone(spec.default);
    if (spec.default !== null && spec.default !== undefined) return spec.default;
    if (spec.type === "object") return {};
    if (spec.type === "array") return [];
    if (spec.type === "boolean") return false;
    return undefined;
  }

  function hint(text) {
    return node("p", {className: "field-description", text});
  }

  function objectFields(schema, path, get, set) {
    const fields = node("div", {className: "grouping"});
    for (const [key, spec] of Object.entries(schema.properties ?? {})) {
      fields.append(field(
        spec, fieldName(key), [...path, key],
        () => get()?.[key], value => set(withProperty(get(), key, value)),
        schema.required?.includes(key),
      ));
    }
    if (schema.additionalProperties && typeof schema.additionalProperties === "object") {
      fields.append(mapEntries(schema, path, get, set));
    } else if (schema.additionalProperties === true || !schema.properties) {
      fields.append(mapEntries(schema, path, get, set));
    }
    return fields;
  }

  function mapEntries(schema, path, get, set) {
    const itemSchema = typeof schema.additionalProperties === "object" ? schema.additionalProperties : {};
    const fixedKeys = new Set(Object.keys(schema.properties ?? {}));
    const container = node("div", {className: "row-list"});

    function render(focusKey) {
      container.replaceChildren();
      for (const key of Object.keys(get() ?? {}).filter(name => !fixedKeys.has(name))) {
        const entry = node("div", {className: "entry"});
        const header = node("div", {className: "entry-top"});
        const keyInput = node("input");
        keyInput.value = key;
        keyInput.setAttribute("aria-label", "Entry key");
        keyInput.addEventListener("input", () => keyInput.setCustomValidity(""));
        keyInput.addEventListener("change", () => {
          const next = keyInput.value;
          if (next === key) return;
          if (!next.trim() || Object.hasOwn(get(), next) || fixedKeys.has(next)) {
            keyInput.setCustomValidity("Enter a non-empty, unique entry key.");
            keyInput.reportValidity();
            return;
          }
          set(withProperty(withProperty(get(), key, undefined), next, get()[key]));
          render(next);
        });
        header.append(keyInput, action("Remove", () => {
          set(withProperty(get(), key, undefined));
          render();
        }));
        entry.append(header, field(itemSchema, key, [...path, key], () => get()?.[key],
          value => set(withProperty(get(), key, value ?? null)), true));
        container.append(entry);
        if (focusKey === key) keyInput.focus();
      }
      const add = action("+ Add entry", () => {
        let index = 1;
        while (Object.hasOwn(get() ?? {}, `entry_${index}`) || fixedKeys.has(`entry_${index}`)) index += 1;
        const key = `entry_${index}`;
        set({...get(), [key]: seed(itemSchema) ?? null});
        render(key);
      });
      container.append(add);
    }
    render();
    return container;
  }

  function arrayEntries(schema, path, get, set) {
    const itemSchema = schema.items ?? {};
    const container = node("div", {className: "row-list"});

    function render(focusIndex) {
      container.replaceChildren();
      const values = Array.isArray(get()) ? get() : [];
      for (const [index, item] of values.entries()) {
        const entry = node("div", {className: "entry"});
        const header = node("div", {className: "entry-top"});
        const title = typeof item?.name === "string" && item.name ? item.name : `Item ${index + 1}`;
        header.append(node("strong", {text: title}), action("Remove", () => {
          set(get().filter((_, position) => position !== index));
          render();
        }));
        const editor = field(itemSchema, `Item ${index + 1}`, [...path, index], () => get()[index], value => {
          const next = [...get()];
          next[index] = value;
          set(next);
        }, true, {open: index === focusIndex});
        entry.append(header, editor);
        container.append(entry);
        if (index === focusIndex) editor.querySelector("input, select, textarea, summary")?.focus();
      }
      const add = action("+ Add item", () => {
        set([...values, seed(itemSchema)]);
        render(values.length);
      });
      add.disabled = Number.isFinite(schema.maxItems) && values.length >= schema.maxItems;
      container.append(add);
    }
    render();
    return container;
  }

  function quantityControl(schema, name, path, get, set, id) {
    const row = node("div", {className: "quantity"});
    const amount = node("input");
    amount.type = "number";
    amount.step = "any";
    amount.id = id;
    amount.placeholder = "Value";
    const current = isRecord(get()) ? get() : {};
    amount.value = current.value ?? "";
    pathFor(amount, [...path, "value"]);
    const standardUnits = schema.units ?? [];
    const unitText = node("input");
    unitText.type = "text";
    unitText.placeholder = "Unit";
    unitText.value = current.unit ?? "";
    unitText.setAttribute("aria-label", `${name} unit`);
    pathFor(unitText, [...path, "unit"]);

    const update = () => {
      const unit = unitText.value.trim();
      const value = amount.valueAsNumber;
      const next = {};
      if (Number.isFinite(value)) next.value = value;
      if (unit) next.unit = unit;
      set(Object.keys(next).length ? next : undefined);
    };

    row.append(amount);
    if (standardUnits.length) {
      const select = node("select");
      select.setAttribute("aria-label", `${name} unit choice`);
      pathFor(select, [...path, "unit"]);
      select.append(option("", "Choose unit"));
      for (const [index, unit] of standardUnits.entries()) select.append(option(String(index + 1), unit));
      select.append(option("custom", "Other unit…"));
      const match = standardUnits.indexOf(current.unit);
      select.value = match >= 0 ? String(match + 1) : current.unit ? "custom" : "";
      unitText.hidden = select.value !== "custom";
      unitText.classList.add("custom-unit");
      select.addEventListener("change", () => {
        unitText.hidden = select.value !== "custom";
        unitText.value = select.value === "custom" ? "" : standardUnits[Number(select.value) - 1] ?? "";
        update();
        if (!unitText.hidden) unitText.focus();
      });
      row.append(select);
    }
    row.append(unitText);
    amount.addEventListener("input", update);
    unitText.addEventListener("input", update);
    return row;
  }

  function primitive(schema, get, set) {
    const current = get();
    if (schema.enum) {
      const select = node("select");
      select.append(option("", schema.default === undefined ? "Choose…" : `Default · ${schema.default}`));
      for (const [index, allowed] of schema.enum.entries()) select.append(option(String(index), String(allowed)));
      const selected = schema.enum.indexOf(current);
      select.value = selected >= 0 ? String(selected) : "";
      select.addEventListener("change", () => set(select.value === "" ? undefined : schema.enum[Number(select.value)]));
      return select;
    }
    if (!["number", "integer", "boolean", "string"].includes(schema.type)) {
      const json = node("textarea");
      json.rows = 2;
      json.placeholder = "JSON value";
      json.value = current === undefined ? "" : JSON.stringify(current);
      json.addEventListener("input", () => {
        try {
          set(json.value.trim() ? JSON.parse(json.value) : undefined);
          json.setCustomValidity("");
        } catch {
          json.setCustomValidity("Enter a valid JSON value.");
        }
      });
      return json;
    }
    const input = node("input");
    if (schema.type === "boolean") {
      input.type = "checkbox";
      input.checked = current ?? schema.default ?? false;
      input.addEventListener("change", () => set(input.checked));
    } else if (schema.type === "number" || schema.type === "integer") {
      input.type = "number";
      input.step = schema.type === "integer" ? "1" : "any";
      if (schema.minimum !== undefined) input.min = schema.minimum;
      if (schema.maximum !== undefined) input.max = schema.maximum;
      input.value = current ?? "";
      input.addEventListener("input", () => set(input.value === "" ? undefined : input.valueAsNumber));
    } else {
      input.type = "text";
      input.value = current ?? "";
      input.addEventListener("input", () => set(input.value || undefined));
    }
    if (schema.default !== undefined && schema.default !== null) input.placeholder = `Default · ${schema.default}`;
    return input;
  }

  function field(raw, name, path, get, set, required = false, options = {}) {
    const schema = describe(raw);
    const wrapper = node("div", {className: "field"});
    const id = `control-${nextId++}`;
    pathFor(wrapper, path);

    function render(open) {
      wrapper.replaceChildren();
      const explicitNull = schema.nullable && get() === null;
      if (collection(schema)) {
        const group = node("details", {className: "group"});
        group.open = open ?? (path.length === 2 && (required || get() !== undefined));
        const summary = node("summary", {text: name});
        if (required) summary.append(node("span", {className: "required", text: " · required"}));
        const body = node("fieldset", {className: "group-body"});
        body.append(node("legend", {className: "visually-hidden", text: name}));
        group.append(summary, body);
        if (schema.description) body.append(hint(schema.description));
        const switches = switchesFor(() => render(true));
        if (switches.childElementCount) body.append(switches);
        if (!explicitNull && (required || get() !== undefined || schema.type === "array")) {
          const editor = schema.type === "array" ? arrayEntries : objectFields;
          body.append(editor(schema, path, get, set));
        }
        wrapper.append(group);
        return;
      }

      wrapper.classList.add("field-leaf");
      const header = node("div", {className: "field-top"});
      const label = node(explicitNull ? "span" : "label", {className: "field-label", text: name});
      label.htmlFor = id;
      header.append(label);
      if (required) header.append(node("span", {className: "required", text: "required"}));
      const switches = switchesFor(() => render());
      if (switches.childElementCount) header.append(switches);
      wrapper.append(header);
      if (schema.description) wrapper.append(hint(schema.description));
      if (!explicitNull) {
        const control = quantity(schema) ? quantityControl(schema, name, path, get, set, id) : primitive(schema, get, set);
        if (!quantity(schema)) {
          control.id = id;
          if (required) control.setAttribute("aria-required", "true");
        }
        wrapper.append(control);
      }
    }

    function switchesFor(refresh) {
      const switches = node("div", {className: "group-controls"});
      const update = value => {
        set(value);
        refresh();
      };
      if (schema.nullable && get() === null) {
        switches.append(node("span", {className: "quiet", text: "Null"}));
        switches.append(action("Set value", () => update(schema.type === "object" ? {} : undefined)));
        if (!required) switches.append(action("Omit", () => update(undefined)));
      } else {
        if (schema.nullable) switches.append(action("Set null", () => update(null)));
        if (!required && collection(schema)) {
          if (get() !== undefined) switches.append(action("Omit", () => update(undefined)));
          else if (schema.type === "object") switches.append(action("Set fields", () => update({})));
        } else if (!required && schema.type === "boolean" && get() !== undefined) {
          switches.append(action("Omit", () => update(undefined)));
        }
      }
      return switches;
    }

    render(options.open);
    return wrapper;
  }

  return objectFields(describe(root), ["inputs"], getInputs, setInputs);
}
