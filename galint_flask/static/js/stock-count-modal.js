(function () {
    function initialize() {
        const searchForm = document.getElementById('topbar-item-search');
        const modalElement = document.getElementById('stockCountModal');
        const form = document.getElementById('stockCountForm');
        const feedback = document.getElementById('stockCountFeedback');
        const details = document.getElementById('stockCountItemDetails');
        if (!searchForm?.dataset.stockCountLookupUrl || !modalElement || !form || !window.bootstrap) {
            return;
        }

        const modal = window.bootstrap.Modal.getOrCreateInstance(modalElement);
        const searchInput = document.getElementById('topbar-item-query');
        const directGroup = document.getElementById('stockCountDirectGroup');
        const packageGroup = document.getElementById('stockCountPackageGroup');
        const directInput = document.getElementById('stockCountDirectValue');
        const packageInput = document.getElementById('stockCountPackageValue');
        const internalInput = document.getElementById('stockCountInternalValue');
        const submitButton = document.getElementById('stockCountSubmit');
        const photoBox = document.getElementById('stockCountPhotoBox');
        const photoLink = document.getElementById('stockCountPhotoLink');
        const photo = document.getElementById('stockCountPhoto');
        const photoEmptyIcon = document.getElementById('stockCountPhotoEmptyIcon');
        const photoEmptyText = document.getElementById('stockCountPhotoEmptyText');
        const nfsBox = document.getElementById('stockCountNfsBox');
        const nfsList = document.getElementById('stockCountNfsList');
        let selectedItem = null;
        let requestVersion = 0;
        // Aberto pela busca do topo: ao fechar, o cursor volta para ela. Aberto por outra tela (ex.: o estoque da
        // linha da Saída, 30/11/2026), fica onde estava.
        let voltarParaBusca = true;

        function focarBusca() {
            if (searchInput && voltarParaBusca) {
                searchInput.value = '';
                searchInput.focus();
            }
        }

        function setFeedback(message, isError) {
            if (!feedback) {
                return;
            }
            feedback.textContent = message || '';
            const tone = isError === 'info' ? 'info' : (isError ? 'danger' : 'success');
            feedback.className = message ? `small alert alert-${tone} py-2` : 'small';
        }

        function setUnit(unit) {
            modalElement.querySelectorAll('[data-stock-unit]').forEach((element) => {
                element.textContent = unit || 'un';
            });
        }

        function showPhotoPlaceholder() {
            if (!photoBox) {
                return;
            }
            photoBox.classList.add('is-empty');
            photoLink?.classList.add('d-none');
            photoLink?.removeAttribute('href');
            photo?.removeAttribute('src');
            photoEmptyIcon?.classList.remove('d-none');
            photoEmptyText?.classList.remove('d-none');
        }

        function renderPhoto(item) {
            const url = String(item.foto_url || '').trim();
            if (!url || !photoBox || !photo || !photoLink) {
                showPhotoPlaceholder();
                return;
            }
            photoBox.classList.remove('is-empty');
            photoLink.classList.remove('d-none');
            photoLink.href = url;
            photo.alt = item.descricao ? `Foto de ${item.descricao}` : 'Foto do item';
            photo.src = url;
            photoEmptyIcon?.classList.add('d-none');
            photoEmptyText?.classList.add('d-none');
        }

        // Arquivo da foto apagado ou corrompido: volta para "Sem foto" em vez do ícone quebrado.
        photo?.addEventListener('error', () => {
            if (photo.getAttribute('src')) {
                showPhotoPlaceholder();
            }
        });

        // Últimas NFs de entrada do item (15/12/2026): de onde veio o que está na prateleira.
        // Sem NF, a caixa some em vez de mostrar texto nenhum.
        function renderNfs(item) {
            if (!nfsBox || !nfsList) {
                return;
            }
            const entradas = Array.isArray(item.ultimas_nfs) ? item.ultimas_nfs : [];
            nfsList.textContent = '';
            nfsBox.classList.toggle('d-none', entradas.length === 0);
            entradas.forEach((nf) => {
                const linha = document.createElement('li');
                const numero = document.createElement('span');
                numero.className = 'stock-count-nf-numero';
                const tipo = String(nf?.tipo_documento || '').trim().toLowerCase();
                numero.textContent = `${tipo && tipo !== 'nf' ? tipo : 'NF'} ${String(nf?.numero || '').trim()}`.trim();
                linha.appendChild(numero);
                const extra = [nf?.data_display, nf?.quantidade_display, nf?.fornecedor]
                    .map((parte) => String(parte || '').trim())
                    .filter(Boolean)
                    .join(' · ');
                if (extra) {
                    const complemento = document.createElement('span');
                    complemento.className = 'stock-count-nf-extra';
                    complemento.textContent = ` · ${extra}`;
                    linha.appendChild(complemento);
                }
                nfsList.appendChild(linha);
            });
        }

        function renderItem(item) {
            selectedItem = item;
            document.getElementById('stockCountItemCode').textContent = `Código: ${item.codigo}`;
            document.getElementById('stockCountItemDescription').textContent = item.descricao || 'Item';
            renderPhoto(item);
            renderNfs(item);
            document.getElementById('stockCountSystemBalance').textContent = item.saldo_display || `${item.saldo} ${item.unidade || 'un'}`;

            const input = item.input || {};
            const packaged = Boolean(input.supports_packaging);
            // Sem "Pode alterar o estoque" (Usuários), a pessoa só consulta foto e saldo (21/11/2026).
            const readOnly = item.pode_ajustar === false;
            const pending = Boolean(item.pre_cadastro_pendente) || readOnly;
            setUnit(input.internal_unit_display || item.unidade || 'un');
            directGroup.classList.toggle('d-none', packaged || readOnly);
            packageGroup.classList.toggle('d-none', !packaged || readOnly);
            submitButton.classList.toggle('d-none', readOnly);
            directInput.disabled = packaged || pending;
            packageInput.disabled = !packaged || pending;
            internalInput.disabled = !packaged || pending;
            directInput.required = !packaged && !pending;
            packageInput.required = packaged && !pending;
            internalInput.required = packaged && !pending;
            directInput.step = input.internal_allow_decimal ? 'any' : '1';
            internalInput.step = input.internal_allow_decimal ? 'any' : '1';
            directInput.value = '';
            packageInput.value = '';
            internalInput.value = '';

            document.getElementById('stockCountPackageHint').textContent =
                input.package_content_display || 'Informe embalagens fechadas e quantidade solta.';
            document.getElementById('stockCountPendingWarning').classList.toggle('d-none', !item.pre_cadastro_pendente);
            submitButton.disabled = pending;
            details.classList.remove('d-none');
            setFeedback(
                readOnly ? 'Só consulta: para alterar o estoque, peça a um administrador para marcar "Pode alterar o estoque" no seu cadastro.' : '',
                readOnly ? 'info' : false
            );
            if (readOnly) {
                return;
            }
            window.setTimeout(() => {
                (packaged ? packageInput : directInput).focus();
            }, 120);
        }

        async function fetchJson(url, options) {
            const requestOptions = {
                credentials: 'same-origin',
                ...options,
                headers: { Accept: 'application/json', ...(options?.headers || {}) },
            };
            const response = window.galintFetchWithAuth
                ? await window.galintFetchWithAuth(
                    url,
                    requestOptions,
                    'Não foi possível acessar a contagem de estoque.'
                )
                : await window.fetch(url, requestOptions);
            let payload;
            try {
                payload = await response.json();
            } catch {
                throw new Error('O servidor retornou uma resposta inválida.');
            }
            return { response, payload };
        }

        // opcoes.voltarParaBusca = false: quem abriu não é a busca do topo (o cursor não vai para ela ao fechar).
        // Ao gravar, avisa a página com o evento "galint:estoque-contado" ({ codigo, changed }).
        window.galintTryOpenStockCountModal = async function (rawCode, opcoes) {
            const code = String(rawCode || '').trim();
            if (!code) {
                return false;
            }
            voltarParaBusca = !(opcoes && opcoes.voltarParaBusca === false);

            const version = ++requestVersion;
            selectedItem = null;
            const lookupUrl = new URL(searchForm.dataset.stockCountLookupUrl, window.location.origin);
            lookupUrl.searchParams.set('codigo', code);
            let result;
            try {
                result = await fetchJson(lookupUrl.toString());
            } catch (error) {
                if (version !== requestVersion) {
                    return true;
                }
                details.classList.add('d-none');
                setFeedback(error?.message || 'Falha ao localizar o item.', true);
                modal.show();
                return true;
            }

            if (version !== requestVersion) {
                return true;
            }
            if (result.response.status === 404) {
                return false;
            }
            if (!result.response.ok || !result.payload?.success) {
                details.classList.add('d-none');
                setFeedback(result.payload?.message || 'Não foi possível localizar o item.', true);
                modal.show();
                return true;
            }

            renderItem(result.payload.item || {});
            if (searchInput) {
                searchInput.value = '';
            }
            modal.show();
            return true;
        };

        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            if (!selectedItem || submitButton.disabled) {
                return;
            }

            const input = selectedItem.input || {};
            const packaged = Boolean(input.supports_packaging);
            const mode = packaged ? 'packages_plus_internal' : 'direct';
            if (!form.reportValidity()) {
                return;
            }

            const data = packaged
                ? {
                    mode,
                    package_quantity: packageInput.value,
                    internal_quantity: internalInput.value,
                }
                : { mode, quantity: directInput.value };
            const confirmQuantity = packaged
                ? `${packageInput.value} ${input.package_plural || 'embalagens'} + ${internalInput.value} ${input.internal_unit_display || 'un'}`
                : `${directInput.value} ${input.internal_unit_display || 'un'}`;
            if (!window.confirm(`Confirmar contagem física de ${confirmQuantity} para "${selectedItem.descricao}"?`)) {
                return;
            }

            const template = searchForm.dataset.stockCountAdjustUrlTemplate || '';
            const url = template.replace('__CODIGO__', encodeURIComponent(selectedItem.codigo));
            submitButton.disabled = true;
            submitButton.innerHTML = '<span class="spinner-border spinner-border-sm me-1" aria-hidden="true"></span> Salvando';
            setFeedback('', false);
            try {
                const { response, payload } = await fetchJson(url, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(data),
                });
                if (!response.ok || !payload?.success) {
                    throw new Error(payload?.message || 'Não foi possível salvar o ajuste.');
                }
                setFeedback(payload.changed ? 'Contagem aplicada e registrada.' : 'O saldo já estava igual à contagem.', false);
                window.dispatchEvent(new CustomEvent('galint:estoque-contado', {
                    detail: { codigo: selectedItem.codigo, changed: Boolean(payload.changed) },
                }));
                window.setTimeout(() => {
                    modal.hide();
                    focarBusca();
                }, 700);
            } catch (error) {
                setFeedback(error?.message || 'Falha ao salvar o ajuste de estoque.', true);
            } finally {
                submitButton.disabled = Boolean(selectedItem?.pre_cadastro_pendente);
                submitButton.textContent = 'Aplicar contagem';
            }
        });

        modalElement.addEventListener('hidden.bs.modal', () => {
            selectedItem = null;
            form.reset();
            details.classList.add('d-none');
            showPhotoPlaceholder();
            nfsBox?.classList.add('d-none');
            if (nfsList) {
                nfsList.textContent = '';
            }
            setFeedback('', false);
            focarBusca();
            voltarParaBusca = true;
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initialize, { once: true });
    } else {
        initialize();
    }
})();
