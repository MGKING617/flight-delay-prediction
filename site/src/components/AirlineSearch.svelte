<script lang="ts">
  import { t, type Locale } from '../i18n';
  import { localizedAirline } from './airportSearch';

  interface Carrier { code: string; name: string; name_ko?: string; markets: string[] }
  interface Props { carriers: Carrier[]; locale: Locale; value?: string; market?: string; allowedCodes?: string[]; onSelectionChange?: () => void; onUnsupported?: () => void }
  let { carriers, locale, value = $bindable(''), market, allowedCodes, onSelectionChange = () => {}, onUnsupported = () => {} }: Props = $props();
  let query = $state('');
  let open = $state(false);
  let activeIndex = $state(0);
  const selected = $derived(carriers.find((carrier) => carrier.code === value));
  const suggestions = $derived.by(() => {
    const term = value ? '' : query.normalize('NFKC').trim().toLocaleLowerCase();
    return carriers.filter((carrier) => [carrier.code, carrier.name, carrier.name_ko ?? '', localizedAirline(carrier.code, carrier.name, 'ko')]
      .some((field) => field.normalize('NFKC').toLocaleLowerCase().includes(term)));
  });
  const description = (carrier: Carrier) => {
    const label = localizedAirline(carrier.code, carrier.name, locale);
    const name = locale === 'ko' && carrier.name_ko && !label.includes(carrier.name_ko)
      ? `${label} / ${carrier.name_ko}` : label;
    return `${carrier.code} · ${name}`;
  };
  $effect(() => { if (!open) query = selected ? description(selected) : ''; });
  function choose(carrier: Carrier) {
    if ((market && !carrier.markets.includes(market)) || (allowedCodes && !allowedCodes.includes(carrier.code))) {
      value = ''; open = false; onSelectionChange(); onUnsupported(); return;
    }
    value = carrier.code; query = description(carrier); open = false; onSelectionChange();
  }
  function chooseUnknown() { value = ''; open = false; onSelectionChange(); onUnsupported(); }
  function edit(event: Event) {
    query = (event.currentTarget as HTMLInputElement).value;
    open = true; activeIndex = 0;
    if (value) { value = ''; onSelectionChange(); }
  }
  function keydown(event: KeyboardEvent) {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (!open) { query = ''; open = true; activeIndex = 0; }
      else if (suggestions.length) activeIndex = (activeIndex + (event.key === 'ArrowDown' ? 1 : -1) + suggestions.length) % suggestions.length;
    } else if (event.key === 'Enter' && open) {
      event.preventDefault();
      const active = suggestions[activeIndex];
      if (active) choose(active);
      else if (query.trim()) chooseUnknown();
    } else if (event.key === 'Escape' && open) { event.preventDefault(); open = false; }
  }
</script>

<div class="airport-search">
  <label for="airline-search">{t(locale, 'airline')}</label>
  <input id="airline-search" type="search" role="combobox" autocomplete="off"
    placeholder={t(locale, 'airlineSearch')} aria-autocomplete="list" aria-controls="airline-options"
    aria-expanded={open} aria-activedescendant={open && suggestions[activeIndex] ? `airline-${suggestions[activeIndex]?.code}` : open && query.trim() && suggestions.length === 0 ? 'airline-unknown' : undefined}
    value={query} onfocus={(event) => { open = true; query = selected ? description(selected) : ''; activeIndex = 0; event.currentTarget.select(); }} oninput={edit}
    onkeydown={keydown} onblur={() => { open = false; }} />
  {#if open}
    <div class="airport-options" id="airline-options" role="listbox" aria-label={t(locale, 'airline')}>
      {#each suggestions as carrier, index (carrier.code)}
        <button id={`airline-${carrier.code}`} type="button" role="option" aria-selected={index === activeIndex}
          class:active={index === activeIndex} onpointerdown={(event) => event.preventDefault()} onclick={() => choose(carrier)}>
          <strong>{description(carrier)}</strong>
        </button>
      {:else}
        {#if query.trim()}
          <button id="airline-unknown" type="button" role="option" aria-selected="true" class="active"
            onpointerdown={(event) => event.preventDefault()} onclick={chooseUnknown}>
            <strong>{t(locale, 'selectTypedAirline', { name: query.trim() })}</strong>
          </button>
        {:else}
          <p>{t(locale, 'noAirlinesFound')}</p>
        {/if}
      {/each}
    </div>
  {/if}
</div>
