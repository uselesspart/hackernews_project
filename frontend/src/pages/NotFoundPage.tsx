import { t as translate, useLanguage } from "../lib/i18n";
import { Link } from "react-router-dom";

import { ErrorState } from "../components/ui";
import { useDocumentTitle } from "../lib/hooks";

export function NotFoundPage() {
  useLanguage();
  useDocumentTitle(translate("Страница не найдена"));
  return (
    <ErrorState title={translate("Такой страницы нет")} alert={false} level={1}>
      <p>{translate("Возможно, ссылка устарела. ")}<Link to="/">{translate("На главную — к поиску технологий")}</Link>
      </p>
    </ErrorState>
  );
}
