# Thread: How many times does sample-service retry?

**Posted by dana_ops on 2025-06-11**

> Does anyone know how many times sample-service retries a failed backend call?

**Reply from lee_sre on 2025-06-12**

According to the operations guide, the service makes up to five attempts in total
before returning an error. We haven't changed anything, so I assume that's what we get.

**Reply from dana_ops on 2025-06-12**

Thanks, that matches what I read in the guide too.
