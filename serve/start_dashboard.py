#!/usr/bin/env python
# -*- coding: utf-8 -*-
import operations


if __name__ == "__main__":
    operations.app.run(host="0.0.0.0", port=5000, debug=False, use_reloader=False)
