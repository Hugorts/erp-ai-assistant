# Which retrieval path should I inspect?

Current workspace: [knowledge corpus, ranking, exact quotes and standalone evaluation](knowledge.md). A question about performing an operation returns an exact passage. A question about an amount queries the actual configured data source. A combined question reconciles business documents and links a fixed definition. Learning an undocumented procedure from a random upload is out of scope.

The standalone `/api/chat` compatibility route for the **older** synthetic client has three short files in [knowledge_base](../knowledge_base) and [legacy sparse retrieval](../rag/embeddings.py). It does not participate in `/api/v3/chat`, does not read the v3 owner library and is absent from Full. Preserve the separation when comparing benchmarks or migrating a client. New additions belong to the [v3 library API](api.md), not the old loader.
