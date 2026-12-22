---
translation:
  sections: [9cac816674181eb0, eb2a7808a8afd6c5, 6993a30c9078a642, 10d151f2cc75317f, 5d4728457f10bbe0, 92742ba36533633d, 2d24a863ee28313e]
  tool: 1
---
# Transports côté client {#client-transports}

Chaque `Client` dialogue avec son serveur via un **transport** : ce qui achemine réellement les messages.

Vous n’en configurez jamais un séparément. `Client` prend un seul argument positionnel et déduit le transport de son type.

Le côté *serveur* de chacun (ce que fait `mcp.run()` et ce que vous déployez) est traité dans **[Exécuter votre serveur](../run/index.md)**.

## Streamable HTTP {#streamable-http}

Passez une URL sous forme de chaîne et vous obtenez **Streamable HTTP**, le transport derrière lequel vous déployez et le premier vers lequel vous tourner :

```python title="client.py" hl_lines="5"
--8<-- "docs_src/client_transports/tutorial002.py"
```

C’est tout le client de production. `Client` enveloppe l’URL dans `streamable_http_client(...)` pour vous, par-dessus un `httpx2.AsyncClient` configuré comme MCP l’exige : un délai d’expiration de 30 secondes pour connect/write/pool, et un délai de lecture de 300 secondes parce que le serveur peut garder un flux de réponse ouvert.

!!! check
    Un `Client` que vous venez de construire n’est **pas** connecté. La construction ne fait que choisir le transport ;
    c’est `async with` qui l’ouvre. Tentez d’accéder à la connexion avant d’y entrer et le SDK vous le signale :

    ```text
    RuntimeError: Client must be used within an async context manager
    ```

    Rien n’a été résolu, récupéré ni lancé quand vous avez écrit `Client("http://...")`. Cette ligne ne coûte rien.

### Fournir votre propre `httpx2.AsyncClient` {#bring-your-own-httpx2asyncclient}

Pour un jeton ou pour OAuth, `Client(url, auth=...)` suffit : consultez **[OAuth](oauth.md)**.

Dès que vous avez besoin de vos propres en-têtes, d’un cookie, d’un proxy, de mTLS ou d’un délai d’expiration différent, construisez le `httpx2.AsyncClient` vous-même et passez-le à `streamable_http_client` :

```python title="client.py" hl_lines="8-13"
--8<-- "docs_src/client_transports/tutorial003.py"
```

Deux points à remarquer :

* Le `httpx2.AsyncClient` vous appartient, donc c’est **vous** qui y entrez et en sortez. Le SDK ne ferme jamais un client qu’il n’a pas créé.
* `streamable_http_client(url, http_client=...)` renvoie un transport, et `Client(transport)` l’accepte comme n’importe quoi d’autre.

Conservez le `timeout=`. C’est celui qu’utilise le client du SDK lui-même (30 secondes, 300 pour les lectures) ; un `httpx2.AsyncClient` construit sans délai d’expiration reçoit la valeur par défaut de `httpx2`, soit 5 secondes, et un appel d’outil qui dure plus longtemps échoue sur une expiration du délai de lecture.

Une remarque sur TLS : `httpx2` vérifie les certificats par rapport au magasin de confiance du système d’exploitation (via
[`truststore`](https://pypi.org/project/truststore/)), et non par rapport à une liste d’autorités de certification embarquée. Dans un environnement sans
magasin d’autorités de certification système utilisable (certains conteneurs minimaux), définissez les variables d’environnement standard `SSL_CERT_FILE`/`SSL_CERT_DIR`
ou passez un `verify=ssl_context` explicite à votre `httpx2.AsyncClient`
(le contexte se trouve dans
[`httpx` et `httpx-sse` remplacés par `httpx2`](../migration.md#httpx-and-httpx-sse-replaced-by-httpx2)).

### Événements SSE plus volumineux {#larger-sse-events}

Passez `max_sse_event_size` lorsqu’un serveur envoie un résultat d’outil ou une notification de grande taille dans un seul événement SSE :

```python title="client.py" hl_lines="6-9"
--8<-- "docs_src/client_transports/tutorial005.py"
```

La valeur par défaut est de 1 Mio par événement, mesurée en octets avant l’analyse de l’événement. La limite s’applique aux
réponses POST, au flux GET et aux flux repris. Un événement trop volumineux dans une réponse POST ou un flux
repris fait échouer cette requête avec une erreur SSE. Sur le flux GET d’arrière-plan, le client journalise
l’erreur et relance le flux. Définissez `max_sse_event_size=None` pour désactiver le plafond lorsque vous faites confiance au
serveur et avez besoin d’événements plus volumineux. Les réponses JSON ne sont pas concernées. Si vous utilisez `ClientSessionGroup`, définissez la
même option sur `StreamableHttpParameters`.

!!! warning
    `streamable_http_client` acceptait autrefois `headers=` et `timeout=` directement. Ce n’est plus le cas :
    ses paramètres sont `url`, `http_client`, `terminate_on_close`, `max_sse_event_size` et
    [`keep_open_on_network_error`](index.md#network-errors). Utilisez `headers=` par habitude et vous obtenez :

    ```text
    TypeError: streamable_http_client() got an unexpected keyword argument 'headers'
    ```

    Les en-têtes, l’authentification, les proxys et les délais d’expiration se trouvent sur l’unique `httpx2.AsyncClient` que vous passez.
    `max_sse_event_size`, lui, s’applique aux lecteurs SSE du transport MCP.

!!! info
    `httpx2` conserve l’API familière de `httpx` ; si vous connaissez `httpx`, vous savez déjà comment gérer ici l’authentification,
    les proxys, les hooks d’événements, les nouvelles tentatives et les limites de connexions. Le SDK n’ajoute rien par-dessus et ne retire
    rien, à l’exception de la [gestion des redirections](#redirects). C’est aussi là qu’OAuth se branche :
    `httpx2.AsyncClient(auth=BrowserAuth(...))`. Tout ce flux est décrit dans **[OAuth](oauth.md)**.

### Un jeton différent pour chaque utilisateur {#a-different-token-for-each-user}

Lorsque votre application appelle un serveur pour le compte de nombreux utilisateurs, donnez à chacun son propre `Client`. Ils peuvent tout de même partager un seul **pool de connexions**, un `httpx2.AsyncHTTPTransport` :

```python title="client.py" hl_lines="9-10 17"
--8<-- "docs_src/client_transports/tutorial006.py"
```

Les requêtes d’Alice portent son jeton, et celles de Bob, le sien. Chaque nouveau `Client` coûte quelques requêtes supplémentaires ; gardez-le donc ouvert tant que l’utilisateur concerné a des appels à faire. Pour obtenir et actualiser ces jetons, consultez **[OAuth pour de nombreux utilisateurs](oauth-many-users.md)**.

* Ici, `async with` porte sur le **pool**, et non sur chaque `httpx2.AsyncClient`. Fermer n’importe quel `httpx2.AsyncClient` ferme le pool partagé, ce qui interrompt les appels de tous les utilisateurs.
* `verify=`, `proxy=` et `limits=` se définissent sur le pool. Avec `transport=`, `httpx2` ignore `HTTP_PROXY` et `HTTPS_PROXY` ; passez donc `proxy=` vous-même s’il vous faut un proxy.
* Un serveur d’avant 2026 peut garder une connexion ouverte pour chaque `Client` connecté ; l’exemple supprime donc la limite par défaut du pool, fixée à 100 connexions.

!!! warning
    N’alternez pas les jetons sur un même `Client` partagé. Il n’a qu’un seul **[cache](caching.md)**, et ce cache
    ne tient pas compte des en-têtes : une ressource lue pour Alice peut être servie à Bob.

### En-têtes propres à chaque requête {#per-request-headers}

Pour un en-tête dont la valeur change d’un appel à l’autre, comme un identifiant de corrélation, conservez la valeur dans une `ContextVar` et ajoutez-la depuis un **hook de requête** :

```python title="client.py" hl_lines="9 12-14 18 24"
--8<-- "docs_src/client_transports/tutorial007.py"
```

Le hook voit les variables de contexte de **la tâche à l’origine de l’appel**. Les deux commandes partagent un même `Client`, et chacune envoie son propre `X-Correlation-ID`. Si votre framework web conserve déjà un identifiant de requête dans une `ContextVar`, lisez celle-là.

!!! tip
    Si seul le serveur MCP a besoin de la valeur, vous pouvez vous passer d’en-tête. Transmettez
    `meta={"com.example/order": "order-1"}` à l’appel, et le gestionnaire (handler) la retrouve dans
    `ctx.request_context.meta`. Cela fonctionne sur tous les transports.

### Redirections {#redirects}

Le transport se connecte à l’URL que vous lui avez donnée, et à cette origine uniquement.

* Une redirection `307`/`308` qui reste sur le même schéma, le même hôte et le même port est suivie, tout comme `http://` → `https://` sur le même hôte. Cela couvre la redirection habituelle de barre oblique finale `/mcp` → `/mcp/`.
* Une redirection vers n’importe quel autre endroit n’est **pas** suivie. L’appel échoue avec :

    ```text
    MCPError: Redirect to https://other.example.com/mcp not followed; use that URL as the endpoint if it is the intended server
    ```

    Si cette URL est bien le serveur que vous visiez, mettez-la dans votre configuration. Sinon, le serveur ou un proxy placé devant lui est mal configuré.

Cela vaut pour tout `httpx2.AsyncClient` que vous passez : son réglage `follow_redirects` n’est pas consulté pour les requêtes MCP, dans un sens comme dans l’autre. Les fournisseurs OAuth du SDK appliquent la même règle à leurs propres requêtes.

!!! tip
    `Redirect to http://… not followed: it would downgrade this HTTPS endpoint to plain HTTP` signifie que le
    serveur se trouve derrière un proxy à terminaison TLS dont il ignore l’existence et qu’il émet des redirections en `http://`.
    Cela se corrige côté serveur (**[Déployer et passer à l’échelle](../run/deploy.md#behind-a-tls-terminating-proxy)**),
    ou en utilisant l’URL `https://…/` exacte que le message suggère.

### Mettre fin à la session {#ending-the-session}

Avec les versions du protocole antérieures à `2026-07-28`, un serveur peut conserver une session pour votre client. Sortir du bloc `async with` y met fin par une requête `DELETE`.

Cela se produit même lorsqu’une portée d’annulation comme `anyio.fail_after()` interrompt le bloc. Dans ce cas, le client attend la réponse du serveur 5 secondes au maximum.

Pour ne pas envoyer cette requête et laisser la session ouverte, passez `terminate_on_close=False` à `streamable_http_client`.

## stdio {#stdio}

Un serveur **stdio** est un sous-processus. Le client le lance, écrit du JSON-RPC sur son stdin et lit du JSON-RPC depuis son stdout. C’est ainsi qu’un hôte de bureau exécute un serveur sur votre machine : un hôte *est* ce code plus une interface utilisateur, et **[Se connecter à un véritable hôte](../get-started/real-host.md)** montre la même relation vue du côté de l’hôte, sous forme de fichier de configuration.

Décrivez le processus avec `StdioServerParameters` et passez-le à `Client` :

```python title="client.py" hl_lines="3-7 11"
--8<-- "docs_src/client_transports/tutorial004.py"
```

Entrer dans le bloc lance le processus. En sortir arrête le sous-processus : fermeture de stdin, attente, arrêt forcé s’il traîne. Vous ne le nettoyez jamais vous-même.

Le stderr du processus enfant va vers le vôtre. Pour l’envoyer ailleurs, construisez le transport vous-même avec `stdio_client` (du module `mcp`) et passez-le à la place : `Client(stdio_client(server, errlog=log_file))`.

Si un résultat contient des octets qui ne sont pas de l’UTF-8 valide, vous obtenez le caractère de remplacement (`U+FFFD`) à leur place. Pour que cet appel lève plutôt une `MCPError`, définissez `encoding_error_handler="strict"` sur l’objet `StdioServerParameters`. Si le serveur utilise un autre encodage, définissez `encoding` en conséquence.

!!! warning
    Le processus enfant n’hérite **pas** de votre environnement. Il reçoit une liste d’autorisation minimale (`HOME`, `LOGNAME`,
    `PATH`, `SHELL`, `TERM` et `USER` sous POSIX), de sorte que rien de sensible ne fuite vers un processus que vous n’avez peut-être
    pas écrit.

    Un serveur qui a besoin d’une clé d’API ne l’y trouvera pas. Passez-la explicitement avec `env=` ; ces
    variables sont fusionnées par-dessus la liste d’autorisation. C’est ce que fait `BOOKSHOP_API_KEY` ci-dessus.

Sous Windows, la liste d’autorisation contient des variables système comme `PATH`, `SYSTEMROOT` et `PROGRAMDATA`. Les noms de variables Windows ne sont pas sensibles à la casse : un `Path` dans `env=` remplace donc tout le `PATH` hérité.

## En mémoire {#in-memory}

Dans un test, il n’y a rien à déployer ni rien à lancer. Passez l’objet serveur lui-même :

```python hl_lines="14"
--8<-- "docs_src/client_transports/tutorial001.py"
```

Pas de sous-processus, pas de port, aucun octet sur une liaison. Le client et le serveur sont deux objets dans le même processus, et l’appel passe tout de même par la véritable couche protocolaire : `search_books` est listé, validé et invoqué exactement comme il le serait via HTTP. La page **[Tests](../get-started/testing.md)** construit tout son modèle autour de lui.

La même forme sert aussi d’API d’intégration : une application qui construit elle-même le serveur peut appeler ses outils sans saut réseau.

## SSE {#sse}

`sse_client(url)`, du module `mcp.client.sse`, est le transport HTTP que Streamable HTTP a remplacé. Enveloppez-le de la même manière, `Client(sse_client("http://localhost:8000/sse"))`, pour dialoguer avec un serveur qui le parle encore, et ne construisez rien de nouveau dessus.

Chaque message du serveur arrive sous la forme d’un seul événement, limité à 1 Mio par défaut. Un événement plus volumineux met fin à la session : le bloc `async with` se termine sur un `ExceptionGroup` contenant une `httpx2.SSEError` qui indique la limite.

Si vous attendez des résultats plus volumineux, passez `max_sse_event_size` (en octets) à `sse_client`. Pour un serveur auquel vous faites confiance, `None` supprime la limite.

Pour modifier la limite dans un `ClientSessionGroup`, ouvrez cette connexion vous-même et ajoutez-la avec [`connect_with_session`](session-groups.md#adding-and-removing-servers).

## Le protocole `Transport` {#the-transport-protocol}

Pour `Client`, tout ce qui précède est une seule et même chose.

Un **transport** est n’importe quel gestionnaire de contexte asynchrone qui produit une paire `(read, write)` de flux de messages : formellement, le protocole `Transport` de `mcp.client`. `Client` résout son argument selon son type : une `str` devient `streamable_http_client(url)`, un `StdioServerParameters` devient `stdio_client(params)`, un objet serveur se connecte dans le processus, et tout le reste est ouvert directement comme transport. C’est cette dernière règle qui explique pourquoi `stdio_client(...)`, `streamable_http_client(...)` et `sse_client(...)` s’insèrent tous au même emplacement, et pourquoi vous pouvez écrire le vôtre.

## Récapitulatif {#recap}

* `Client("http://.../mcp")` (une URL) se connecte via Streamable HTTP, le transport de production.
* `Client(url, auth=...)` ajoute l’authentification. Les en-têtes, les proxys et les délais d’expiration vont sur un `httpx2.AsyncClient` que vous passez à `streamable_http_client(url, http_client=...)`. Il n’y a pas de mot-clé `headers=`.
* Utilisez `streamable_http_client(url, max_sse_event_size=...)` pour modifier la limite en octets de chaque événement SSE.
* Chaque utilisateur a son propre `Client`, et tous peuvent partager un pool de connexions. Utilisez un hook de requête `httpx2` pour définir des en-têtes propres à chaque requête.
* Les redirections ne sont suivies qu’à l’intérieur de l’origine de l’URL (une redirection `307`/`308` de barre oblique finale), plus `http`→`https` sur le même hôte. Tout le reste échoue avec `Redirect to … not followed` ; configurez l’URL finale.
* stdio s’écrit `Client(StdioServerParameters(...))`. Ne l’enveloppez vous-même dans `stdio_client(...)` que pour rediriger le stderr du processus enfant.
* Le sous-processus reçoit un environnement sous liste d’autorisation, pas le vôtre ; `env=` s’y ajoute.
* `Client(mcp)` (l’objet serveur) se connecte en mémoire. Utilisez-le dans les tests, ou pour intégrer un serveur dans l’application qui l’a construit.
* Un transport est tout ce sur quoi vous pouvez faire `async with x as (read, write)`. `Client` transmet directement à ce protocole tout ce qui n’est ni un objet serveur, ni une URL, ni un `StdioServerParameters`.
* Construire un `Client` choisit le transport. `async with` l’ouvre.

Une fois le transport ouvert, les deux côtés doivent s’accorder sur une version du protocole. En temps normal, vous n’y pensez jamais ; le jour où vous devez y penser, la page à consulter est **[Versions du protocole](../protocol-versions.md)**.
